import aiosqlite
from quart import jsonify
from config import DATABASE
from util.rate_limit import api_rate_limit
from .blueprint import script_bp


@script_bp.route("/api/global-scripts", methods=["GET"])
@api_rate_limit()
async def api_get_global_scripts():
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        rows = await (
            await db.execute(
                "SELECT id, name, created_at FROM scripts WHERE is_global = 1 ORDER BY name"
            )
        ).fetchall()
    return jsonify({"scripts": [dict(r) for r in rows]})


@script_bp.route("/api/all-scripts", methods=["GET"])
@api_rate_limit()
async def api_get_all_scripts():
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        rows = await (
            await db.execute(
                """
            SELECT s.id, s.name, s.is_global, s.created_at, u.pcname as user_name
            FROM scripts s
            LEFT JOIN user u ON s.user_id = u.id
            ORDER BY s.is_global DESC, s.name
            """
            )
        ).fetchall()
    formatted = []
    for r in rows:
        d = dict(r)
        if d["is_global"]:
            d["display_name"] = f"[Global] {d['name']}"
        else:
            user_part = (
                f" ({d['user_name']})" if d.get("user_name") else " (Unassigned)"
            )
            d["display_name"] = f"[User] {d['name']}{user_part}"
        formatted.append(d)
    return jsonify({"scripts": formatted})


@script_bp.route("/api/users-by-group/<int:group_id>", methods=["GET"])
@api_rate_limit()
async def api_get_users_by_group(group_id):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        users = await (
            await db.execute(
                """
            SELECT u.id, u.pcname, u.ip_address, u.is_active
            FROM user u
            JOIN client_group_assignments cga ON u.id = cga.client_id
            WHERE cga.group_id = ?
            ORDER BY u.is_active DESC, u.pcname ASC
            """,
                (group_id,),
            )
        ).fetchall()
    return jsonify({"users": [dict(u) for u in users]})


@script_bp.route("/api/users-by-tag/<int:tag_id>", methods=["GET"])
@api_rate_limit()
async def api_get_users_by_tag(tag_id):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        users = await (
            await db.execute(
                """
            SELECT u.id, u.pcname, u.ip_address, u.is_active
            FROM user u
            JOIN client_tag_assignments cta ON u.id = cta.client_id
            WHERE cta.tag_id = ?
            ORDER BY u.is_active DESC, u.pcname ASC
            """,
                (tag_id,),
            )
        ).fetchall()
    return jsonify({"users": [dict(u) for u in users]})


@script_bp.route("/api/users", methods=["GET"])
@api_rate_limit()
async def api_get_all_users():
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        users = await (
            await db.execute(
                "SELECT id, pcname, ip_address, is_active FROM user ORDER BY is_active DESC, pcname ASC"
            )
        ).fetchall()
    return jsonify(
        [
            {
                "id": u["id"],
                "pcname": u["pcname"],
                "ip": u["ip_address"],
                "is_active": u["is_active"],
            }
            for u in users
        ]
    )


@script_bp.route("/api/clients", methods=["GET"])
@api_rate_limit()
async def api_get_all_clients():
    return await api_get_all_users()
