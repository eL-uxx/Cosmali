import base64
import datetime
import aiosqlite
import html
from quart import request, jsonify

from config import DATABASE
from util.rate_limit import api_rate_limit


def sanitize_input(value):
    if isinstance(value, str):
        return html.escape(value)
    return value


def register_client_routes(app):
    """Register client API routes with the app"""

    @app.route("/api/client/<base64_hwid>", methods=["POST", "GET"])
    @api_rate_limit()
    async def client_endpoint(base64_hwid):
        """Unified endpoint for client communication - handles both registration and command fetching"""
        try:

            hwid = base64.b64decode(base64_hwid).decode("utf-8")
            client_ip = request.remote_addr

            if request.method == "POST":

                if not request.is_json:
                    return (
                        jsonify(
                            {"status": "error", "message": "Invalid request format"}
                        ),
                        400,
                    )

                client_data = await request.get_json()

                if "PCINFO" in client_data:
                    pcinfo = client_data["PCINFO"]
                    country_code = sanitize_input(pcinfo.get("country_code", "Unknown"))
                    hostname = sanitize_input(
                        pcinfo.get("hostname", f"unknown-{client_ip}")
                    )
                    latitude = float(pcinfo.get("lat", 0.0))
                    longitude = float(pcinfo.get("lon", 0.0))

                    async with aiosqlite.connect(DATABASE) as db:
                        db.row_factory = aiosqlite.Row

                        async with db.execute(
                            "SELECT id, is_blacklisted, blacklist_reason FROM user WHERE hwid = ?",
                            [hwid],
                        ) as cursor:
                            user = await cursor.fetchone()

                        if user:
                            if user["is_blacklisted"]:
                                return (
                                    jsonify(
                                        {
                                            "status": "error",
                                            "message": "Access denied - account blacklisted",
                                            "reason": user["blacklist_reason"]
                                            or "No reason provided",
                                        }
                                    ),
                                    403,
                                )

                            await db.execute(
                                """
                                UPDATE user 
                                SET last_ping = CURRENT_TIMESTAMP, 
                                    is_active = 1,
                                    ip_address = ?,
                                    country = ?,
                                    hostname = ?,
                                    latitude = ?,
                                    longitude = ?
                                WHERE hwid = ?
                                """,
                                [
                                    client_ip,
                                    country_code,
                                    hostname,
                                    latitude,
                                    longitude,
                                    hwid,
                                ],
                            )
                            await db.commit()

                            return jsonify(
                                {
                                    "status": "success",
                                    "message": "Ping received",
                                    "user_type": "existing",
                                    "new_run": False,
                                    "scripts": [],
                                }
                            )
                        else:

                            await db.execute(
                                """
                                INSERT INTO user 
                                (pcname, ip_address, country, latitude, longitude, last_ping, first_ping, is_active, hwid, hostname) 
                                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 1, ?, ?)
                                """,
                                [
                                    hostname,
                                    client_ip,
                                    country_code,
                                    latitude,
                                    longitude,
                                    hwid,
                                    hostname,
                                ],
                            )
                            await db.commit()

                            # new user id
                            async with db.execute(
                                "SELECT id FROM user WHERE hwid = ?", [hwid]
                            ) as cur:
                                new_user = await cur.fetchone()

                            if new_user:
                                new_user_id = new_user["id"]

                                async with db.execute(
                                    "SELECT COUNT(*) FROM scripts WHERE user_id = ? AND is_global = 0 AND executed = 0 AND name LIKE '[EXECUTE] %'",
                                    [new_user_id],
                                ) as cnt_cur:
                                    row_cnt = await cnt_cur.fetchone()
                                    global_script_count = row_cnt[0] if row_cnt else 0
                            else:
                                global_script_count = 0

                            try:
                                from cwebsocket.web_sockets import (
                                    broadcast,
                                )

                                async with db.execute(
                                    "SELECT id, pcname, ip_address, country, last_ping, is_active, hostname FROM user WHERE hwid = ?",
                                    [hwid],
                                ) as cur:
                                    new_user_row = await cur.fetchone()
                                if new_user_row:
                                    await broadcast(
                                        {
                                            "type": "new_user",
                                            "data": {
                                                "id": new_user_row["id"],
                                                "pcname": new_user_row["pcname"],
                                                "ip_address": new_user_row[
                                                    "ip_address"
                                                ],
                                                "country": new_user_row["country"],
                                                "last_ping": new_user_row["last_ping"],
                                                "is_active": new_user_row["is_active"],
                                                "hostname": new_user_row["hostname"],
                                            },
                                        }
                                    )
                            except Exception as _e:  # noqa: F841
                                pass

                            return jsonify(
                                {
                                    "status": "success",
                                    "message": "New client registered",
                                    "user_type": "new",
                                    "auto_load": False,
                                    "auto_load_script": [],
                                    "new_run": global_script_count > 0,
                                    "scripts": [],
                                }
                            )

                return (
                    jsonify({"status": "error", "message": "Invalid data format"}),
                    400,
                )

            else:  # get requests

                async with aiosqlite.connect(DATABASE) as db:
                    db.row_factory = aiosqlite.Row

                    async with db.execute(
                        "SELECT id, is_blacklisted, blacklist_reason FROM user WHERE hwid = ?",
                        [hwid],
                    ) as cursor:
                        user = await cursor.fetchone()

                    if not user:
                        return (
                            jsonify({"status": "error", "message": "Unknown client"}),
                            404,
                        )

                    # check blacklist
                    if user["is_blacklisted"]:
                        return (
                            jsonify(
                                {
                                    "status": "error",
                                    "message": "Access denied - account blacklisted",
                                    "reason": user["blacklist_reason"]
                                    or "No reason provided",
                                }
                            ),
                            403,
                        )

                    await db.execute(
                        """
                        UPDATE user 
                        SET last_ping = CURRENT_TIMESTAMP, 
                            is_active = 1
                        WHERE hwid = ?
                        """,
                        [hwid],
                    )
                    await db.commit()

                    try:
                        from cwebsocket.web_sockets import (
                            broadcast,
                        )  # local import to avoid cycles

                        async with db.execute(
                            "SELECT id, pcname, ip_address, country, last_ping, is_active, hostname FROM user WHERE hwid = ?",
                            [hwid],
                        ) as cur2:
                            row = await cur2.fetchone()
                        if row:
                            await broadcast(
                                {
                                    "type": "user_update",
                                    "data": {
                                        "id": row["id"],
                                        "pcname": row["pcname"],
                                        "ip_address": row["ip_address"],
                                        "country": row["country"],
                                        "last_ping": row["last_ping"],
                                        "is_active": row["is_active"],
                                        "hostname": row["hostname"],
                                    },
                                }
                            )
                    except Exception as _e:  # noqa: F841
                        pass

                    async with db.execute(
                        """
                        SELECT s.id, s.content
                        FROM scripts s
                        JOIN user u ON s.user_id = u.id
                        WHERE u.hwid = ? AND s.executed = 0
                        ORDER BY s.id DESC
                        """,
                        [hwid],
                    ) as cursor:
                        user_scripts_rows = await cursor.fetchall()

                    async with db.execute(
                        """
                        SELECT s.id, s.content
                        FROM scripts s
                        WHERE s.is_global = 1
                          AND NOT EXISTS (
                            SELECT 1 FROM script_execution_logs l
                            WHERE l.script_id = s.id AND l.client_id = ? AND l.status = 'completed'
                          )
                        ORDER BY s.id DESC
                        """,
                        [user["id"]],
                    ) as gcur:
                        global_scripts_rows = await gcur.fetchall()

                    scripts = list(user_scripts_rows) + list(global_scripts_rows)

                    script_list = []
                    for script in scripts:
                        script_id = script["id"]
                        script_content = script["content"]
                        script_base64 = base64.b64encode(
                            script_content.encode()
                        ).decode()
                        script_list.append(script_base64)

                        if script_id in [row["id"] for row in user_scripts_rows]:
                            await db.execute(
                                "UPDATE scripts SET executed = 1 WHERE id = ?",
                                [script_id],
                            )

                            await db.execute(
                                """
                                UPDATE script_execution_logs 
                                SET status = 'completed', execution_end = CURRENT_TIMESTAMP, is_global = 0
                                WHERE script_id = ? AND client_id = ? AND status = 'pending'
                                """,
                                [script_id, user["id"]],
                            )
                        else:
                            await db.execute(
                                """
                                INSERT OR IGNORE INTO script_execution_logs (script_id, client_id, execution_start, execution_end, status, is_global)
                                VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 'completed', 1)
                                """,
                                [script_id, user["id"]],
                            )

                    await db.commit()

                    try:
                        from cwebsocket.web_sockets import broadcast

                        async with db.execute(
                            "SELECT id, pcname, ip_address, country, last_ping, is_active, hostname FROM user WHERE hwid = ?",
                            [hwid],
                        ) as cur2:
                            row = await cur2.fetchone()
                        if row:
                            await broadcast(
                                {
                                    "type": "user_update",
                                    "data": {
                                        "id": row["id"],
                                        "pcname": row["pcname"],
                                        "ip_address": row["ip_address"],
                                        "country": row["country"],
                                        "last_ping": row["last_ping"],
                                        "is_active": row["is_active"],
                                        "hostname": row["hostname"],
                                    },
                                }
                            )
                    except Exception:
                        pass

                    return jsonify(
                        {
                            "status": "success",
                            "new_run": len(script_list) > 0,
                            "scripts": script_list,
                        }
                    )

        except Exception as e:
            print(f"Error processing client request: {e}")
            return jsonify({"status": "error", "message": "Server error"}), 500

    @app.route("/log", methods=["POST"])
    @api_rate_limit()
    async def client_log():
        """Endpoint for clients to send log messages"""
        if not request.is_json:
            return (
                jsonify({"status": "error", "message": "Invalid request format"}),
                400,
            )

        try:
            log_data = await request.get_json()
            hwid = sanitize_input(log_data.get("HWID", ""))
            error_message = sanitize_input(log_data.get("error_message", ""))
            log_type = sanitize_input(log_data.get("type", ""))

            print(f"Client log from {hwid}: [{log_type}] {error_message}")

            return jsonify({"status": "success"})

        except Exception as e:
            print(f"Error processing client log: {e}")
            return jsonify({"status": "error", "message": "Server error"}), 500

    return app
