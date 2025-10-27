from quart import Blueprint, render_template, request, jsonify, send_file
import os
import tempfile
from util.builder.payload_builder import PayloadBuilder
from util.blacklist.ip_blacklist import black_list_ip

builder_bp = Blueprint("builder", __name__)


@builder_bp.route("/builder", methods=["GET"])
@black_list_ip()
async def builder_page():
    """Render the builder page"""
    return await render_template("builder/builder.html", active_page="builder")


@builder_bp.route("/api/build-payload", methods=["POST"])
@black_list_ip()
async def build_payload():
    """API endpoint to build a custom payload with optional compression.

    Accepted JSON body:
        hostname_port (str, required)
        compressed (bool) -> if true include gzip+base64 string
        wrapper (bool) -> if true include single-line PowerShell wrapper
    """
    try:
        data = await request.get_json()
        hostname_port = data.get("hostname_port")
        want_compressed = bool(data.get("compressed"))
        want_wrapper = bool(data.get("wrapper"))

        if not hostname_port:
            return (
                jsonify({"status": "error", "message": "hostname_port is required"}),
                400,
            )

        builder = PayloadBuilder()
        payload = builder.build_custom_payload(hostname_port)
        resp = {
            "status": "success",
            "payload": payload,
            "payload_base64": builder.get_payload_as_base64(hostname_port),
        }

        if want_compressed or want_wrapper:
            wrapper, compressed_b64 = builder.get_wrapper_for_compressed(hostname_port)
            resp["compressed_base64"] = compressed_b64
            resp["wrapper"] = wrapper if want_wrapper else None

        try:
            resp["size_stats"] = builder.get_size_stats(hostname_port)
        except Exception:
            resp["size_stats"] = None

        return jsonify(resp)
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@builder_bp.route("/api/download-payload", methods=["POST"])
@black_list_ip()
async def download_payload():
    """Download the generated (optionally compressed wrapper) payload file.

    JSON body:
        hostname_port (str) required
        wrapper (bool) -> if true deliver wrapper.ps1 else raw payload
    """
    try:
        data = await request.get_json()
        hostname_port = data.get("hostname_port")
        want_wrapper = bool(data.get("wrapper"))

        if not hostname_port:
            return (
                jsonify({"status": "error", "message": "hostname_port is required"}),
                400,
            )

        builder = PayloadBuilder()

        temp_dir = tempfile.mkdtemp()
        filename = "wrapper.ps1" if want_wrapper else "out.ps1"
        temp_file = os.path.join(temp_dir, filename)

        if want_wrapper:
            builder.save_compressed_wrapper(hostname_port, temp_file)
        else:
            builder.save_custom_payload(hostname_port, temp_file)

        return await send_file(
            temp_file,
            as_attachment=True,
            attachment_filename=filename,
            mimetype="application/octet-stream",
        )
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500
