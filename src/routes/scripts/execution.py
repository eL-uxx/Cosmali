import aiosqlite
from quart import request, jsonify, redirect, url_for, render_template
from config import DATABASE
from util.blacklist.ip_blacklist import black_list_ip
from util.rate_limit import api_rate_limit
from .blueprint import script_bp, sanitize_input


@script_bp.route("/execute/<int:script_id>", methods=["POST"])
@black_list_ip()
async def execute_script(script_id):
    user_id = sanitize_input(request.args.get("user_id"))
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        script = await (
            await db.execute("SELECT * FROM scripts WHERE id = ?", (script_id,))
        ).fetchone()
        if not script:
            return "Script not found", 404
        target_user_id = script["user_id"] or user_id
        if not target_user_id:
            return "No target user specified", 400
        if not await (
            await db.execute("SELECT hwid FROM user WHERE id = ?", (target_user_id,))
        ).fetchone():
            return "User not found", 404
        await db.execute("UPDATE scripts SET executed = 0 WHERE id = ?", (script_id,))
        await db.execute(
            """
            INSERT INTO script_execution_logs (script_id, client_id, execution_start, status)
            VALUES (?, ?, CURRENT_TIMESTAMP, 'pending')
            """,
            (script_id, target_user_id),
        )
        await db.commit()
    return redirect(url_for("script.user_scripts", user_id=target_user_id))


@script_bp.route("/check-execution/<int:script_id>", methods=["GET"])
@api_rate_limit()
async def check_execution(script_id):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        row = await (
            await db.execute("SELECT executed FROM scripts WHERE id = ?", (script_id,))
        ).fetchone()
        if not row:
            return jsonify({"status": "error", "message": "Script not found"}), 404
    return jsonify(
        {"status": "success", "executed": bool(row["executed"]), "script_id": script_id}
    )


@script_bp.route("/global")
@black_list_ip()
async def global_scripts():
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        globals_rows = await (
            await db.execute(
                "SELECT * FROM scripts WHERE is_global = 1 ORDER BY created_at DESC"
            )
        ).fetchall()
        users = await (
            await db.execute(
                "SELECT id, pcname, ip_address, is_active FROM user ORDER BY is_active DESC, pcname ASC"
            )
        ).fetchall()
        groups = await (
            await db.execute("SELECT * FROM client_groups ORDER BY name")
        ).fetchall()
        tags = await (
            await db.execute("SELECT * FROM client_tags ORDER BY name")
        ).fetchall()
    return await render_template(
        "scripts/global_scripts.html",
        global_scripts=[dict(s) for s in globals_rows],
        users=[dict(u) for u in users],
        groups=[dict(g) for g in groups],
        tags=[dict(t) for t in tags],
        active_page="global_scripts",
    )


@script_bp.route("/add-global", methods=["POST"])
@black_list_ip()
async def add_global_script():
    form = await request.form
    name = sanitize_input(form.get("name"))
    content = form.get("content")
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute(
            """INSERT INTO scripts (name, content, is_global, user_id) VALUES (?, ?, 1, NULL)""",
            (name, content),
        )
        script_id = cursor.lastrowid

        # do not queue per-user copies. clients will receive global scripts dynamically.

        await db.commit()
    return redirect(url_for("script.global_scripts"))


@script_bp.route("/execute-global", methods=["POST"])
@black_list_ip()
async def execute_global_script():
    form = await request.form
    script_id = sanitize_input(form.get("script_id"))
    selected_users = [sanitize_input(u) for u in form.getlist("selected_users")]
    if not script_id or not selected_users:
        return "Script ID and at least one user are required", 400
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        exists = await (
            await db.execute(
                "SELECT 1 FROM scripts WHERE id = ? AND is_global = 1", (script_id,)
            )
        ).fetchone()
        if not exists:
            return "Script not found", 404

        for user_id in selected_users:
            await db.execute(
                """
                INSERT INTO scripts (name, content, is_global, user_id, executed)
                SELECT '[EXECUTE] ' || s.name, s.content, 0, ?, 0
                FROM scripts s
                WHERE s.id = ?
                  AND NOT EXISTS (
                        SELECT 1 FROM scripts ds
                        WHERE ds.user_id = ?
                          AND ds.is_global = 0
                          AND ds.name LIKE '[EXECUTE] ' || s.name || '%'
                  )
                """,
                (user_id, script_id, user_id),
            )
        await db.commit()
    return redirect(url_for("script.global_scripts"))


@script_bp.route("/reset-global", methods=["POST"])
@black_list_ip()
async def reset_global_script():
    """Reset a global script so all clients will receive it again.

    Implementation: delete completed execution logs for this script so dynamic delivery will include it again.
    """
    form = await request.form
    script_id = sanitize_input(form.get("script_id"))
    if not script_id:
        return "Script ID is required", 400
    async with aiosqlite.connect(DATABASE) as db:
        row = await (
            await db.execute(
                "SELECT 1 FROM scripts WHERE id = ? AND is_global = 1", (script_id,)
            )
        ).fetchone()
        if not row:
            return "Not a global script or not found", 404

        await db.execute(
            "DELETE FROM script_execution_logs WHERE script_id = ? AND status = 'completed'",
            (script_id,),
        )
        await db.commit()
    return redirect(url_for("script.manage_scripts"))


@script_bp.route("/api/execute-script", methods=["POST"])
@api_rate_limit()
async def api_execute_script():
    form = await request.form
    script_id = form.get("script_id")
    user_id = form.get("user_id")
    background = form.get("background", "false").lower() == "true"
    notes = form.get("notes", "")  # reserved for future logging
    if not script_id or not user_id:
        return (
            jsonify(
                {"status": "error", "message": "Script ID and User ID are required"}
            ),
            400,
        )
    try:
        async with aiosqlite.connect(DATABASE) as db:
            script_row = await (
                await db.execute(
                    "SELECT name, content FROM scripts WHERE id = ?", (script_id,)
                )
            ).fetchone()
            if not script_row:
                return jsonify({"status": "error", "message": "Script not found"}), 404
            user_row = await (
                await db.execute(
                    "SELECT hwid, pcname FROM user WHERE id = ?", (user_id,)
                )
            ).fetchone()
            if not user_row:
                return jsonify({"status": "error", "message": "User not found"}), 404
            script_name, script_content = script_row
            hwid, pcname = user_row
            await db.execute(
                """INSERT INTO script_execution_logs (script_id, client_id, execution_start, status, is_global) VALUES (?, ?, CURRENT_TIMESTAMP, 'pending', 0)""",
                (script_id, user_id),
            )
            await db.execute(
                """INSERT INTO scripts (name, content, is_global, user_id, executed) VALUES (?, ?, 0, ?, 0)""",
                (f"[EXECUTE] {script_name}", script_content, user_id),
            )
            await db.commit()
        return jsonify(
            {
                "status": "success",
                "message": f"Script '{script_name}' queued for execution on {pcname}",
                "script_id": script_id,
                "user_id": user_id,
                "background": background,
            }
        )
    except Exception as e:  # noqa
        from .blueprint import logger

        logger.error(f"Error executing script: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500
