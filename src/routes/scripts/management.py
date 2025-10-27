import aiosqlite
from quart import render_template, request, jsonify, redirect, url_for

from config import DATABASE
from util.blacklist.ip_blacklist import black_list_ip
from .blueprint import script_bp, sanitize_input


@script_bp.route("/manage")
@black_list_ip()
async def manage_scripts():
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        scripts_cur = await db.execute(
            """
            SELECT 
                s.*, 
                u.pcname as user_name,
                CASE WHEN s.is_global = 1 THEN (
                    SELECT COUNT(*) FROM script_execution_logs l 
                    WHERE l.script_id = s.id AND l.status = 'completed'
                ) ELSE (
                    SELECT COUNT(*) FROM script_execution_logs l 
                    WHERE l.script_id = s.id AND l.status = 'completed'
                ) END AS run_count,
                CASE WHEN s.is_global = 1 THEN (
                    SELECT MAX(l.execution_end) FROM script_execution_logs l 
                    WHERE l.script_id = s.id AND l.status = 'completed'
                ) ELSE (
                    SELECT MAX(execution_end) FROM script_execution_logs l 
                    WHERE l.script_id = s.id AND l.status = 'completed'
                ) END AS last_run_at,
                CASE WHEN s.is_global = 1 THEN (
                    SELECT COUNT(*) 
                    FROM user uu 
                    WHERE (uu.is_blacklisted = 0 OR uu.is_blacklisted IS NULL)
                      AND NOT EXISTS (
                        SELECT 1 FROM script_execution_logs l
                        WHERE l.script_id = s.id AND l.client_id = uu.id AND l.status = 'completed'
                      )
                ) ELSE (
                    SELECT COUNT(*) FROM script_execution_logs l 
                    WHERE l.script_id = s.id AND l.status = 'pending'
                ) END AS pending_runs
            FROM scripts s 
            LEFT JOIN user u ON s.user_id = u.id 
            ORDER BY s.created_at DESC
            """
        )
        all_scripts = await scripts_cur.fetchall()
        users_cur = await db.execute(
            "SELECT id, pcname, ip_address FROM user ORDER BY pcname"
        )
        users = await users_cur.fetchall()
        groups = await (
            await db.execute("SELECT * FROM client_groups ORDER BY name")
        ).fetchall()
        tags = await (
            await db.execute("SELECT * FROM client_tags ORDER BY name")
        ).fetchall()

    return await render_template(
        "scripts/manage_scripts.html",
        scripts=[dict(s) for s in all_scripts],
        users=[dict(u) for u in users],
        groups=[dict(g) for g in groups],
        tags=[dict(t) for t in tags],
        active_page="scripts",
    )


@script_bp.route("/api/clients")
@black_list_ip()
async def list_clients():
    """Return minimal client info for execution modal search/filter."""
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        rows = await (
            await db.execute(
                "SELECT id, pcname, ip_address as ip, is_active FROM user ORDER BY is_active DESC, pcname ASC"
            )
        ).fetchall()
    return jsonify([dict(r) for r in rows])


@script_bp.route("/download/<int:script_id>")
@black_list_ip()
async def download_script(script_id):
    """Download a script as a .ps1 file."""
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        row = await (
            await db.execute(
                "SELECT name, content FROM scripts WHERE id = ?", (script_id,)
            )
        ).fetchone()
        if not row:
            return "Not found", 404
    from quart import Response

    filename = f"{row['name'].replace(' ', '_')}.ps1"
    return Response(
        row["content"],
        headers={
            "Content-Type": "text/plain; charset=utf-8",
            "Content-Disposition": f"attachment; filename={filename}",
            "Cache-Control": "no-cache",
        },
    )


@script_bp.route("/user/<int:user_id>")
@black_list_ip()
async def user_scripts(user_id):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        user = await (
            await db.execute("SELECT * FROM user WHERE id = ?", (user_id,))
        ).fetchone()
        if not user:
            return "User not found", 404
        user_scripts_rows = await (
            await db.execute(
                "SELECT * FROM scripts WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            )
        ).fetchall()
        global_scripts_rows = await (
            await db.execute(
                "SELECT * FROM scripts WHERE is_global = 1 ORDER BY created_at DESC"
            )
        ).fetchall()
    return await render_template(
        "scripts/user_scripts.html",
        user=dict(user),
        user_scripts=[dict(s) for s in user_scripts_rows],
        global_scripts=[dict(s) for s in global_scripts_rows],
        active_page="dashboard",
    )


@script_bp.route("/add", methods=["POST"])
@black_list_ip()
async def add_script():
    form = await request.form
    name = sanitize_input(form.get("name"))
    content = form.get("content")
    user_id = sanitize_input(form.get("user_id"))
    if not user_id:
        return "User ID is required", 400
    async with aiosqlite.connect(DATABASE) as db:
        if not await (
            await db.execute("SELECT id FROM user WHERE id = ?", (user_id,))
        ).fetchone():
            return "User not found", 404
        await db.execute(
            """
            INSERT INTO scripts (name, content, is_global, user_id)
            VALUES (?, ?, 0, ?)
            """,
            (name, content, user_id),
        )
        await db.commit()
    return redirect(url_for("script.user_scripts", user_id=user_id))


@script_bp.route("/update", methods=["POST"])
@black_list_ip()
async def update_script():
    form = await request.form
    script_id = sanitize_input(form.get("script_id"))
    name = sanitize_input(form.get("name"))
    content = form.get("content")
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        script = await (
            await db.execute("SELECT user_id FROM scripts WHERE id = ?", (script_id,))
        ).fetchone()
        if not script:
            return "Script not found", 404
        user_id = script["user_id"]
        await db.execute(
            """UPDATE scripts SET name = ?, content = ?, executed = 0 WHERE id = ?""",
            (name, content, script_id),
        )
        await db.commit()
    return redirect(url_for("script.user_scripts", user_id=user_id))


@script_bp.route("/delete/<int:script_id>", methods=["POST"])
@black_list_ip()
async def delete_script(script_id):
    import logging
    from .blueprint import logger

    try:
        async with aiosqlite.connect(DATABASE) as db:
            db.row_factory = aiosqlite.Row
            script = await (
                await db.execute(
                    "SELECT user_id, is_global FROM scripts WHERE id = ?", (script_id,)
                )
            ).fetchone()
            if not script:
                return jsonify({"status": "error", "message": "Script not found"}), 404
            for table in (
                "script_versions",
                "script_test_results",
                "script_collection_items",
            ):
                await db.execute(
                    f"DELETE FROM {table} WHERE script_id = ?", (script_id,)
                )
            await db.execute("DELETE FROM scripts WHERE id = ?", (script_id,))
            await db.commit()
        return jsonify({"status": "success", "message": "Script deleted successfully"})
    except Exception as e:  # noqa
        logger.error(f"Error deleting script {script_id}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@script_bp.route("/create", methods=["POST"])
@black_list_ip()
async def create_script():
    form = await request.form
    name = sanitize_input(form.get("name"))
    content = form.get("content")
    script_type = sanitize_input(form.get("script_type", "user"))
    user_id = sanitize_input(form.get("user_id")) if form.get("user_id") else None
    description = sanitize_input(form.get("description", ""))
    if not name or not content:
        return (
            jsonify({"status": "error", "message": "Name and content are required"}),
            400,
        )
    is_global = 1 if script_type == "global" else 0
    actual_user_id = None if is_global else user_id
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """INSERT INTO scripts (name, content, user_id, is_global, description) VALUES (?, ?, ?, ?, ?)""",
            (name, content, actual_user_id, is_global, description),
        )
        script_id = cursor.lastrowid

        # if this is a global script, do not create per-user copies. Delivery occurs dynamically per client.

        await db.commit()
    return jsonify(
        {
            "status": "success",
            "message": "Script created successfully",
            "script_id": script_id,
        }
    )


@script_bp.route("/update-type", methods=["POST"])
@black_list_ip()
async def update_script_type():
    form = await request.form
    script_id = sanitize_input(form.get("script_id"))
    script_type = sanitize_input(form.get("script_type"))
    user_id = sanitize_input(form.get("user_id")) if form.get("user_id") else None
    is_global = 1 if script_type == "global" else 0
    actual_user_id = None if is_global else user_id
    async with aiosqlite.connect(DATABASE) as db:
        await db.execute(
            "UPDATE scripts SET is_global = ?, user_id = ? WHERE id = ?",
            (is_global, actual_user_id, script_id),
        )
        await db.commit()
    return jsonify(
        {"status": "success", "message": f"Script updated to {script_type} type"}
    )


@script_bp.route("/duplicate/<int:script_id>", methods=["POST"])
@black_list_ip()
async def duplicate_script(script_id):
    form = await request.form
    new_name = sanitize_input(form.get("new_name"))
    script_type = sanitize_input(form.get("script_type", "user"))
    user_id = sanitize_input(form.get("user_id")) if form.get("user_id") else None
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        original = await (
            await db.execute("SELECT * FROM scripts WHERE id = ?", (script_id,))
        ).fetchone()
        if not original:
            return jsonify({"status": "error", "message": "Script not found"}), 404
        is_global = 1 if script_type == "global" else 0
        actual_user_id = None if is_global else user_id
        name = new_name if new_name else f"{original['name']} (Copy)"
        cursor = await db.execute(
            """INSERT INTO scripts (name, content, user_id, is_global, description) VALUES (?, ?, ?, ?, ?)""",
            (
                name,
                original["content"],
                actual_user_id,
                is_global,
                original.get("description", ""),
            ),
        )
        new_script_id = cursor.lastrowid
        await db.commit()
    return jsonify(
        {
            "status": "success",
            "message": "Script duplicated successfully",
            "script_id": new_script_id,
        }
    )


@script_bp.route("/api/filter-scripts", methods=["POST"])
@black_list_ip()
async def filter_scripts():
    form = await request.form
    script_type = form.get("script_type")
    user_id = form.get("user_id")
    search_term = form.get("search_term", "").lower()
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        query = "SELECT s.*, u.pcname as user_name FROM scripts s LEFT JOIN user u ON s.user_id = u.id WHERE 1=1"
        params: list = []
        if script_type == "global":
            query += " AND s.is_global = 1"
        elif script_type == "user":
            query += " AND s.is_global = 0"
        if user_id and user_id != "all":
            query += " AND s.user_id = ?"
            params.append(user_id)
        if search_term:
            query += " AND (LOWER(s.name) LIKE ? OR LOWER(s.content) LIKE ?)"
            like = f"%{search_term}%"
            params.extend([like, like])
        query += " ORDER BY s.created_at DESC"
        scripts = await (await db.execute(query, params)).fetchall()
    return jsonify({"status": "success", "scripts": [dict(s) for s in scripts]})


@script_bp.route("/api/script-stats")
@black_list_ip()
async def get_script_stats():
    async with aiosqlite.connect(DATABASE) as db:
        total = (
            await (await db.execute("SELECT COUNT(*) as total FROM scripts")).fetchone()
        )[0]
        global_count = (
            await (
                await db.execute(
                    "SELECT COUNT(*) as total FROM scripts WHERE is_global = 1"
                )
            ).fetchone()
        )[0]
        user_count = (
            await (
                await db.execute(
                    "SELECT COUNT(*) as total FROM scripts WHERE is_global = 0"
                )
            ).fetchone()
        )[0]
        user_stats = await (
            await db.execute(
                """
            SELECT u.id, u.pcname, COUNT(s.id) as script_count, MAX(s.created_at) as last_script
            FROM user u
            LEFT JOIN scripts s ON u.id = s.user_id
            GROUP BY u.id, u.pcname
            ORDER BY script_count DESC
            LIMIT 10
            """
            )
        ).fetchall()
        recent_scripts = await (
            await db.execute(
                """
            SELECT s.name, s.created_at, u.pcname as user_name, s.is_global
            FROM scripts s
            LEFT JOIN user u ON s.user_id = u.id
            ORDER BY s.created_at DESC
            LIMIT 5
            """
            )
        ).fetchall()
    user_breakdown = [
        {
            "user_id": row[0],
            "pcname": row[1],
            "script_count": row[2],
            "last_script": row[3],
        }
        for row in user_stats
    ]
    recent_activity = [
        {"name": r[0], "created_at": r[1], "user_name": r[2], "is_global": r[3]}
        for r in recent_scripts
    ]
    return jsonify(
        {
            "status": "success",
            "stats": {
                "total_scripts": total,
                "global_scripts": global_count,
                "user_scripts": user_count,
                "user_breakdown": user_breakdown,
                "recent_activity": recent_activity,
            },
        }
    )
