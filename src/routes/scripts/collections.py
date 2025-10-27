from datetime import datetime
import aiosqlite
from quart import request, jsonify, Response
from config import DATABASE
from util.blacklist.ip_blacklist import black_list_ip
from .blueprint import script_bp, sanitize_input, logger


@script_bp.route("/export-collection", methods=["POST"])
@black_list_ip()
async def export_script_collection():
    form = await request.form
    script_ids_json = form.get("script_ids")
    collection_name = sanitize_input(form.get("collection_name", "Exported Scripts"))
    description = sanitize_input(form.get("description", ""))
    try:
        import json

        script_ids = json.loads(script_ids_json) if script_ids_json else []
        if not script_ids:
            return jsonify({"status": "error", "message": "No scripts selected"}), 400
        async with aiosqlite.connect(DATABASE) as db:
            db.row_factory = aiosqlite.Row
            placeholders = ",".join("?" * len(script_ids))
            scripts = await (
                await db.execute(
                    f"SELECT id, name, content, is_global FROM scripts WHERE id IN ({placeholders})",
                    script_ids,
                )
            ).fetchall()
        export_data = {
            "collection_name": collection_name,
            "description": description,
            "exported_at": datetime.now().isoformat(),
            "version": "1.0",
            "scripts": [
                {
                    "name": s["name"],
                    "content": s["content"],
                    "is_global": s["is_global"],
                    "description": "",
                }
                for s in scripts
            ],
        }
        json_data = json.dumps(export_data, indent=2)
        return Response(
            json_data,
            mimetype="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{collection_name}.json"'
            },
        )
    except json.JSONDecodeError:
        return jsonify({"status": "error", "message": "Invalid script IDs format"}), 400
    except Exception as e:  # noqa
        logger.error(f"Error exporting collection: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@script_bp.route("/import-collection", methods=["POST"])
@black_list_ip()
async def import_script_collection():
    files = await request.files
    form = await request.form
    try:
        import json

        if "file" in files and files["file"]:
            file_content = files["file"].read()
            import_data = (
                file_content.decode("utf-8")
                if isinstance(file_content, bytes)
                else file_content
            )
        elif "import_data" in form:
            import_data = form.get("import_data")
        else:
            return (
                jsonify({"status": "error", "message": "No file or data provided"}),
                400,
            )
        if not import_data:
            return jsonify({"status": "error", "message": "No data to import"}), 400
        data = json.loads(import_data)
        if "scripts" not in data:
            return (
                jsonify({"status": "error", "message": "Invalid collection format"}),
                400,
            )
        async with aiosqlite.connect(DATABASE) as db:
            imported = skipped = 0
            for script_data in data["scripts"]:
                existing = await (
                    await db.execute(
                        "SELECT id FROM scripts WHERE name = ? AND is_global = ?",
                        (script_data.get("name"), script_data.get("is_global", 0)),
                    )
                ).fetchone()
                if existing:
                    skipped += 1
                    continue
                try:
                    await db.execute(
                        """INSERT INTO scripts (name, content, is_global, executed, description) VALUES (?, ?, ?, 0, ?)""",
                        (
                            script_data.get("name", "Imported Script"),
                            script_data.get("content", ""),
                            script_data.get("is_global", 0),
                            script_data.get("description", ""),
                        ),
                    )
                except Exception:
                    await db.execute(
                        """INSERT INTO scripts (name, content, is_global, executed) VALUES (?, ?, ?, 0)""",
                        (
                            script_data.get("name", "Imported Script"),
                            script_data.get("content", ""),
                            script_data.get("is_global", 0),
                        ),
                    )
                imported += 1
            await db.commit()
        return jsonify(
            {
                "status": "success",
                "message": f"Imported {imported} scripts, skipped {skipped} duplicates",
                "imported_count": imported,
                "skipped_count": skipped,
            }
        )
    except json.JSONDecodeError:
        return jsonify({"status": "error", "message": "Invalid JSON format"}), 400
    except Exception as e:  # noqa
        return jsonify({"status": "error", "message": str(e)}), 500
