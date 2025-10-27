import asyncio
import json
import tempfile
import os
import aiosqlite
from quart import request, jsonify

from config import DATABASE
from util.blacklist.ip_blacklist import black_list_ip
from .blueprint import script_bp, sanitize_input, logger
from util.scripts.ps_ast import analyze_powershell_ast as run_ps_ast
from util.scripts.obfuscator import obfuscate_with_powercrypt, ObfuscationError


@script_bp.route("/version-history/<int:script_id>", methods=["GET"])
@black_list_ip()
async def get_script_versions(script_id):
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        script = await (
            await db.execute("SELECT name FROM scripts WHERE id = ?", (script_id,))
        ).fetchone()
        if not script:
            return jsonify({"status": "error", "message": "Script not found"}), 404
        versions = await (
            await db.execute(
                """SELECT * FROM script_versions WHERE script_id = ? ORDER BY version_number DESC""",
                (script_id,),
            )
        ).fetchall()
    return jsonify(
        {
            "status": "success",
            "script_name": script["name"],
            "versions": [dict(v) for v in versions],
        }
    )


@script_bp.route("/save-version", methods=["POST"])
@black_list_ip()
async def save_script_version():
    form = await request.form
    script_id = sanitize_input(form.get("script_id"))
    content = form.get("content")
    change_description = sanitize_input(form.get("change_description", ""))
    async with aiosqlite.connect(DATABASE) as db:
        next_version = (
            await (
                await db.execute(
                    "SELECT COALESCE(MAX(version_number), 0) FROM script_versions WHERE script_id = ?",
                    (script_id,),
                )
            ).fetchone()
        )[0] + 1
        await db.execute(
            """INSERT INTO script_versions (script_id, version_number, content, change_description) VALUES (?, ?, ?, ?)""",
            (script_id, next_version, content, change_description),
        )
        await db.execute(
            "UPDATE scripts SET content = ? WHERE id = ?", (content, script_id)
        )
        await db.commit()
    return jsonify(
        {
            "status": "success",
            "message": f"Version {next_version} saved successfully",
            "version_number": next_version,
        }
    )


@script_bp.route("/test-script", methods=["POST"])
@black_list_ip()
async def test_script():
    form = await request.form
    content = form.get("content")
    script_id = sanitize_input(form.get("script_id"))
    if not content or content.strip() == "":
        return jsonify(
            {
                "status": "success",
                "syntax_valid": False,
                "syntax_errors": ["Script content is empty"],
                "risk_level": "low",
                "dangerous_commands": [],
                "ast_analysis": {},
                "analysis": {"lines": 0, "characters": 0, "commands_detected": 0},
            }
        )
    ast_result = await analyze_powershell_ast(content)
    dangerous_commands = [
        "Remove-Item",
        "rd",
        "del",
        "rmdir",
        "Format-Volume",
        "Clear-Disk",
        "Stop-Process",
        "taskkill",
        "Restart-Computer",
        "Stop-Computer",
        "Set-ExecutionPolicy",
        "Invoke-Expression",
        "iex",
        "New-Object System.Net.WebClient",
        "DownloadFile",
        "DownloadString",
        "Start-Process",
        "Invoke-Command",
        "Invoke-WmiMethod",
        "Get-WmiObject",
        "New-Service",
        "Set-Service",
        "Add-Computer",
        "Remove-Computer",
    ]
    content_lower = content.lower()
    dangerous_found = [
        cmd for cmd in dangerous_commands if cmd.lower() in content_lower
    ]
    risk_level = "low"
    if dangerous_found:
        if any(
            cmd in ["Format-Volume", "Clear-Disk", "Stop-Computer"]
            for cmd in dangerous_found
        ):
            risk_level = "critical"
        elif any(
            cmd
            in [
                "Remove-Item",
                "Stop-Process",
                "Restart-Computer",
                "Set-ExecutionPolicy",
            ]
            for cmd in dangerous_found
        ):
            risk_level = "high"
        else:
            risk_level = "medium"
    if ast_result.get("has_invoke_expression") or ast_result.get(
        "has_download_commands"
    ):
        risk_level = (
            "medium"
            if risk_level == "low"
            else ("high" if risk_level == "medium" else risk_level)
        )
    if script_id:
        async with aiosqlite.connect(DATABASE) as db:
            await db.execute(
                """INSERT INTO script_test_results (script_id, test_content, syntax_valid, syntax_errors, estimated_risk_level) VALUES (?, ?, ?, ?, ?)""",
                (
                    script_id,
                    content,
                    ast_result["syntax_valid"],
                    "; ".join(ast_result["syntax_errors"]),
                    risk_level,
                ),
            )
            await db.commit()
    return jsonify(
        {
            "status": "success",
            "syntax_valid": ast_result.get("syntax_valid", False),
            "syntax_errors": ast_result.get("syntax_errors", []),
            "risk_level": risk_level,
            "dangerous_commands": dangerous_found,
            "ast_analysis": {
                "complexity_score": ast_result.get("complexity_score", 0),
                "command_count": ast_result.get("command_count", 0),
                "function_count": ast_result.get("function_count", 0),
                "variables": ast_result.get("variables") or [],
                "has_invoke_expression": ast_result.get("has_invoke_expression", False),
                "has_download_commands": ast_result.get("has_download_commands", False),
                "ast_info": ast_result.get("ast_info") or {},
                "parse_errors": ast_result.get("parse_errors") or [],
                "extent": (ast_result.get("ast_info") or {}).get("extent") or {},
                "has_param_block": (ast_result.get("ast_info") or {}).get(
                    "has_param_block", False
                ),
                "has_begin_block": (ast_result.get("ast_info") or {}).get(
                    "has_begin_block", False
                ),
                "has_process_block": (ast_result.get("ast_info") or {}).get(
                    "has_process_block", False
                ),
                "has_end_block": (ast_result.get("ast_info") or {}).get(
                    "has_end_block", False
                ),
            },
            "analysis": {
                "lines": len(content.split("\n")),
                "characters": len(content),
                "commands_detected": ast_result.get("command_count", 0),
                "functions_defined": ast_result.get("function_count", 0),
                "variables_used": len(ast_result.get("variables") or []),
                "complexity_score": ast_result.get("complexity_score", 0),
            },
        }
    )


async def analyze_powershell_ast(script_content: str):
    return await run_ps_ast(script_content)
    return {
        "syntax_valid": False,
        "syntax_errors": ["Analysis error"],
        "ast_info": {},
        "command_count": 0,
        "function_count": 0,
        "variables": [],
        "has_invoke_expression": False,
        "has_download_commands": False,
        "complexity_score": 0,
        "parse_errors": [],
    }


# Backwards compatibility for legacy frontend frfr
@script_bp.route("/user-test-script", methods=["POST"])
@black_list_ip()
async def user_test_script():  # thin wrapper
    return await test_script()


@script_bp.route("/obfuscate", methods=["POST"])
@black_list_ip()
async def obfuscate_script():
    """Obfuscate a PowerShell script using the external 'powercrypt' tool.

    Expects JSON with { "content": "..." } or form field 'content'.
    Implementation writes content to a temporary .ps1 file and runs:
        powercrypt <tempfile>
    capturing stdout as the obfuscated result.
    """
    try:
        content = None
        try:
            if request.is_json:
                body = await request.get_json()
                if isinstance(body, dict):
                    content = body.get("content")
        except Exception:
            content = None
        if content is None:
            form = await request.form
            content = form.get("content")

        if not content or not str(content).strip():
            return jsonify({"status": "error", "message": "No content provided"}), 200

        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".ps1", delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(content)
            tmp_path = tmp.name

        if os.name != "nt":
            return (
                jsonify(
                    {
                        "status": "error",
                        "message": "Obfuscation is only supported on Windows hosts (PowerCrypt is a Windows executable).",
                    }
                ),
                200,
            )

        try:
            obf = await obfuscate_with_powercrypt(tmp_path)
            return jsonify({"status": "success", "obfuscated": obf})
        except ObfuscationError as ex:
            return jsonify({"status": "error", "message": str(ex)}), 200
    except Exception as e:
        logger.error(f"Obfuscation route error: {type(e).__name__}: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500
    finally:
        try:
            if "tmp_path" in locals() and os.path.exists(tmp_path):
                os.unlink(tmp_path)
        except Exception:
            pass
