import asyncio
from quart import render_template, request, redirect, url_for, jsonify
import aiosqlite

from util.blacklist.ip_blacklist import black_list_ip
from util.system.stats import get_system_stats
from util.db.user_queries import get_users, get_user_count
from util.helpers.time_format import format_time_ago
from util.pagination import create_pagination_info
from config import DATABASE


def register_dashboard_routes(app):
    """Register dashboard routes with the app"""

    @app.route("/")
    @app.route("/dashboard")
    @black_list_ip()
    async def dashboard():

        try:
            page = int(request.args.get("page", 1))
            if page < 1:
                page = 1
        except (TypeError, ValueError):
            page = 1

        search_term = request.args.get("search", None)

        per_page = 10
        offset = (page - 1) * per_page

        sort_by = request.args.get("sort", "id")
        order = request.args.get("order", "asc")

        allowed_columns = [
            "id",
            "pcname",
            "ip_address",
            "country",
            "last_ping",
            "first_ping",
            "is_active",
            "hwid",
            "hostname",
        ]
        if sort_by not in allowed_columns:
            sort_by = "id"

        if order not in ["asc", "desc"]:
            order = "asc"

        users, total = await asyncio.gather(
            get_users(offset, per_page, sort_by, order, search_term),
            get_user_count(search_term),
        )

        for user in users:
            user["last_ping_formatted"] = format_time_ago(user["last_ping"])
            user["first_ping_formatted"] = format_time_ago(user["first_ping"])

        system_stats = get_system_stats()

        async with aiosqlite.connect(DATABASE) as db:
            db.row_factory = aiosqlite.Row

            cursor = await db.execute("SELECT * FROM client_groups ORDER BY name")
            groups = await cursor.fetchall()

            cursor = await db.execute("SELECT * FROM client_tags ORDER BY name")
            tags = await cursor.fetchall()

            if users:
                user_ids = [str(user["id"]) for user in users]
                placeholders = ",".join("?" * len(user_ids))
                cursor = await db.execute(
                    f"""
                    SELECT cga.client_id, cg.id, cg.name, cg.color
                    FROM client_group_assignments cga
                    JOIN client_groups cg ON cga.group_id = cg.id
                    WHERE cga.client_id IN ({placeholders})
                    """,
                    user_ids,
                )
                group_assignments = await cursor.fetchall()

                cursor = await db.execute(
                    f"""
                    SELECT cta.client_id, ct.id, ct.name, ct.color
                    FROM client_tag_assignments cta
                    JOIN client_tags ct ON cta.tag_id = ct.id
                    WHERE cta.client_id IN ({placeholders})
                    """,
                    user_ids,
                )
                tag_assignments = await cursor.fetchall()

                user_groups = {}
                user_tags = {}

                for assignment in group_assignments:
                    if assignment["client_id"] not in user_groups:
                        user_groups[assignment["client_id"]] = []
                    user_groups[assignment["client_id"]].append(dict(assignment))

                for assignment in tag_assignments:
                    if assignment["client_id"] not in user_tags:
                        user_tags[assignment["client_id"]] = []
                    user_tags[assignment["client_id"]].append(dict(assignment))

                for user in users:
                    user["groups"] = user_groups.get(user["id"], [])
                    user["tags"] = user_tags.get(user["id"], [])

        pagination = create_pagination_info(page, per_page, total)

        if request.args.get("format") == "json":
            return jsonify(
                {
                    "users": [
                        {
                            "id": u["id"],
                            "pcname": u["pcname"],
                            "ip_address": u["ip_address"],
                            "country": u["country"],
                            "is_active": u["is_active"],
                            "last_ping": u["last_ping"],
                            "last_ping_formatted": u["last_ping_formatted"],
                            "hostname": u.get("hostname"),
                            "groups": u.get("groups", []),
                            "tags": u.get("tags", []),
                        }
                        for u in users
                    ],
                    "pagination": pagination,
                    "total": total,
                }
            )

        return await render_template(
            "dashboard.html",
            users=users,
            pagination=pagination,
            active_page="dashboard",
            current_sort=sort_by,
            current_order=order,
            system_stats=system_stats,
            total_users=total,
            search_term=search_term,
            groups=[dict(g) for g in groups],
            tags=[dict(t) for t in tags],
        )

    @app.route("/blacklisted")
    @black_list_ip()
    async def blacklisted_users():
        """View blacklisted users"""
        try:
            page = int(request.args.get("page", 1))
            if page < 1:
                page = 1
        except (TypeError, ValueError):
            page = 1

        search_term = request.args.get("search", None)
        per_page = 10
        offset = (page - 1) * per_page
        sort_by = request.args.get("sort", "blacklisted_at")
        order = request.args.get("order", "desc")

        allowed_columns = [
            "id",
            "pcname",
            "ip_address",
            "country",
            "last_ping",
            "first_ping",
            "is_active",
            "hwid",
            "hostname",
            "blacklisted_at",
        ]
        if sort_by not in allowed_columns:
            sort_by = "blacklisted_at"
        if order not in ["asc", "desc"]:
            order = "desc"

        users, total = await asyncio.gather(
            get_users(
                offset, per_page, sort_by, order, search_term, include_blacklisted=True
            ),
            get_user_count(search_term, include_blacklisted=True),
        )

        for user in users:
            user["last_ping_formatted"] = format_time_ago(user["last_ping"])
            user["first_ping_formatted"] = format_time_ago(user["first_ping"])
            if user.get("blacklisted_at"):
                user["blacklisted_at_formatted"] = format_time_ago(
                    user["blacklisted_at"]
                )

        pagination = create_pagination_info(page, per_page, total)

        return await render_template(
            "blacklisted_users.html",
            users=users,
            pagination=pagination,
            active_page="blacklisted",
            current_sort=sort_by,
            current_order=order,
            total_users=total,
            search_term=search_term,
        )

    @app.route("/delete_user/<int:user_id>", methods=["POST"])
    @black_list_ip()
    async def delete_user(user_id):
        """Blacklist a user (soft delete)"""
        try:
            async with aiosqlite.connect(DATABASE) as db:
                db.row_factory = aiosqlite.Row

                cursor = await db.execute(
                    "SELECT hwid, pcname, is_blacklisted FROM user WHERE id = ?",
                    (user_id,),
                )
                user = await cursor.fetchone()

                if not user:
                    return (
                        jsonify({"status": "error", "message": "User not found"}),
                        404,
                    )

                if user["is_blacklisted"]:
                    return jsonify(
                        {"status": "error", "message": "User is already blacklisted"}
                    )

                await db.execute(
                    """
                    UPDATE user 
                    SET is_blacklisted = 1, 
                        blacklisted_at = CURRENT_TIMESTAMP,
                        blacklist_reason = 'Blacklisted via dashboard'
                    WHERE id = ?
                    """,
                    (user_id,),
                )
                await db.commit()

                return jsonify(
                    {
                        "status": "success",
                        "message": f"User '{user['pcname']}' has been blacklisted",
                    }
                )

        except Exception as e:
            print(f"Error blacklisting user: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/unblacklist_user/<int:user_id>", methods=["POST"])
    @black_list_ip()
    async def unblacklist_user(user_id):
        """Remove a user from blacklist"""
        try:
            async with aiosqlite.connect(DATABASE) as db:
                db.row_factory = aiosqlite.Row

                cursor = await db.execute(
                    "SELECT pcname, is_blacklisted FROM user WHERE id = ?", (user_id,)
                )
                user = await cursor.fetchone()

                if not user:
                    return (
                        jsonify({"status": "error", "message": "User not found"}),
                        404,
                    )

                if not user["is_blacklisted"]:
                    return jsonify(
                        {"status": "error", "message": "User is not blacklisted"}
                    )

                await db.execute(
                    """
                    UPDATE user 
                    SET is_blacklisted = 0, 
                        blacklisted_at = NULL,
                        blacklist_reason = NULL
                    WHERE id = ?
                    """,
                    (user_id,),
                )
                await db.commit()

                return jsonify(
                    {
                        "status": "success",
                        "message": f"User '{user['pcname']}' has been removed from blacklist",
                    }
                )

        except Exception as e:
            print(f"Error unblacklisting user: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/force_delete_user/<int:user_id>", methods=["POST"])
    @black_list_ip()
    async def force_delete_user(user_id):
        """Permanently delete a user from the database"""
        try:
            async with aiosqlite.connect(DATABASE) as db:
                db.row_factory = aiosqlite.Row

                cursor = await db.execute(
                    "SELECT pcname FROM user WHERE id = ?", (user_id,)
                )
                user = await cursor.fetchone()

                if not user:
                    return (
                        jsonify({"status": "error", "message": "User not found"}),
                        404,
                    )

                await db.execute("DELETE FROM scripts WHERE user_id = ?", (user_id,))

                await db.execute(
                    "DELETE FROM client_group_assignments WHERE client_id = ?",
                    (user_id,),
                )

                await db.execute(
                    "DELETE FROM client_tag_assignments WHERE client_id = ?", (user_id,)
                )

                await db.execute("DELETE FROM user WHERE id = ?", (user_id,))
                await db.commit()

                return jsonify(
                    {
                        "status": "success",
                        "message": f"User '{user['pcname']}' has been permanently deleted",
                    }
                )

        except Exception as e:
            print(f"Error force deleting user: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/bulk-delete", methods=["POST"])
    @black_list_ip()
    async def bulk_delete_users():
        """Blacklist multiple users"""
        form = await request.form
        user_ids = [int(uid) for uid in form.getlist("user_ids") if uid.isdigit()]

        print(f"Bulk blacklist request received. Form data: {form}")
        print(f"Parsed user IDs: {user_ids}")

        if not user_ids:
            print("No user IDs found in request")
            return jsonify({"status": "error", "message": "No users selected"}), 400

        try:
            async with aiosqlite.connect(DATABASE) as db:
                db.row_factory = aiosqlite.Row

                blacklisted_count = 0
                already_blacklisted_count = 0

                for user_id in user_ids:
                    cursor = await db.execute(
                        "SELECT pcname, is_blacklisted FROM user WHERE id = ?",
                        (user_id,),
                    )
                    user = await cursor.fetchone()

                    if not user:
                        print(f"User {user_id} not found, skipping")
                        continue

                    if user["is_blacklisted"]:
                        already_blacklisted_count += 1
                        continue

                    await db.execute(
                        """
                        UPDATE user 
                        SET is_blacklisted = 1, 
                            blacklisted_at = CURRENT_TIMESTAMP,
                            blacklist_reason = 'Bulk blacklist via dashboard'
                        WHERE id = ?
                        """,
                        (user_id,),
                    )
                    blacklisted_count += 1

                await db.commit()

                message = f"Blacklisted {blacklisted_count} users"
                if already_blacklisted_count > 0:
                    message += f", {already_blacklisted_count} were already blacklisted"

                return jsonify({"status": "success", "message": message})

        except Exception as e:
            print(f"Error bulk blacklisting users: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/bulk-assign-group", methods=["POST"])
    @black_list_ip()
    async def bulk_assign_group():
        """Assign multiple users to a group"""
        form = await request.form
        user_ids = [int(uid) for uid in form.getlist("user_ids") if uid.isdigit()]
        group_id = form.get("group_id")

        if not user_ids or not group_id:
            return (
                jsonify(
                    {"status": "error", "message": "Users and group must be selected"}
                ),
                400,
            )

        try:
            async with aiosqlite.connect(DATABASE) as db:
                placeholders = ",".join("?" * len(user_ids))
                await db.execute(
                    f"DELETE FROM client_group_assignments WHERE group_id = ? AND client_id IN ({placeholders})",
                    [group_id] + user_ids,
                )

                for user_id in user_ids:
                    await db.execute(
                        "INSERT INTO client_group_assignments (client_id, group_id) VALUES (?, ?)",
                        (user_id, group_id),
                    )
                await db.commit()

                return jsonify(
                    {
                        "status": "success",
                        "message": f"Assigned {len(user_ids)} users to group",
                    }
                )
        except Exception as e:
            print(f"Error bulk assigning group: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/bulk-assign-tag", methods=["POST"])
    @black_list_ip()
    async def bulk_assign_tag():
        """Assign multiple users to a tag"""
        form = await request.form
        user_ids = [int(uid) for uid in form.getlist("user_ids") if uid.isdigit()]
        tag_id = form.get("tag_id")

        if not user_ids or not tag_id:
            return (
                jsonify(
                    {"status": "error", "message": "Users and tag must be selected"}
                ),
                400,
            )

        try:
            async with aiosqlite.connect(DATABASE) as db:
                for user_id in user_ids:
                    await db.execute(
                        "INSERT OR IGNORE INTO client_tag_assignments (client_id, tag_id) VALUES (?, ?)",
                        (user_id, tag_id),
                    )
                await db.commit()

                return jsonify(
                    {"status": "success", "message": f"Tagged {len(user_ids)} users"}
                )
        except Exception as e:
            print(f"Error bulk assigning tag: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    @app.route("/bulk-execute-script", methods=["POST"])
    @black_list_ip()
    async def bulk_execute_script():
        """Execute a script on multiple users"""
        form = await request.form
        user_ids = [int(uid) for uid in form.getlist("user_ids") if uid.isdigit()]
        script_id = form.get("script_id")

        if not user_ids or not script_id:
            return (
                jsonify(
                    {"status": "error", "message": "Users and script must be selected"}
                ),
                400,
            )

        try:
            async with aiosqlite.connect(DATABASE) as db:
                cursor = await db.execute(
                    "SELECT name, content FROM scripts WHERE id = ?", (script_id,)
                )
                script = await cursor.fetchone()

                if not script:
                    return (
                        jsonify({"status": "error", "message": "Script not found"}),
                        404,
                    )

                script_name, script_content = script

                for user_id in user_ids:
                    await db.execute(
                        """
                        INSERT INTO scripts (name, content, is_global, user_id, executed)
                        VALUES (?, ?, 0, ?, 0)
                        """,
                        (f"[BULK] {script_name}", script_content, user_id),
                    )
                await db.commit()

                return jsonify(
                    {
                        "status": "success",
                        "message": f"Queued script for execution on {len(user_ids)} users",
                    }
                )
        except Exception as e:
            print(f"Error bulk executing script: {e}")
            return jsonify({"status": "error", "message": str(e)}), 500

    return app
