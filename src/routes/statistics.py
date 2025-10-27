from quart import Blueprint, render_template
import aiosqlite
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from config import DATABASE
from util.system.stats import get_system_stats
from util.blacklist.ip_blacklist import black_list_ip

statistics_bp = Blueprint("statistics", __name__)


@statistics_bp.route("/statistics")
@black_list_ip()
async def statistics_page():
    """Display statistics about clients and system"""

    system_stats = get_system_stats()

    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row

        cursor = await db.execute("SELECT COUNT(*) as total FROM user")
        total_users = (await cursor.fetchone())["total"]

        cursor = await db.execute(
            "SELECT COUNT(*) as active FROM user WHERE is_active = 1"
        )
        active_users = (await cursor.fetchone())["active"]

        cursor = await db.execute(
            "SELECT country, COUNT(*) as count FROM user WHERE country IS NOT NULL GROUP BY country ORDER BY count DESC"
        )
        country_data = await cursor.fetchall()
        country_stats = [
            {"name": row["country"], "count": row["count"]} for row in country_data
        ]

        total_with_country = sum(item["count"] for item in country_stats)
        if total_with_country > 0:
            for item in country_stats:
                item["percentage"] = round(
                    (item["count"] / total_with_country) * 100, 1
                )

        today = datetime.now()
        two_weeks_ago = today - timedelta(days=14)
        two_weeks_ago_str = two_weeks_ago.strftime("%Y-%m-%d")

        cursor = await db.execute(
            "SELECT date(first_ping) as date, COUNT(*) as count FROM user "
            "WHERE date(first_ping) >= ? GROUP BY date(first_ping) ORDER BY date(first_ping)",
            [two_weeks_ago_str],
        )
        registration_data = await cursor.fetchall()

        date_counts = {row["date"]: row["count"] for row in registration_data}
        registration_trend = []

        for i in range(14):
            date_key = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            registration_trend.append(
                {"date": date_key, "count": date_counts.get(date_key, 0)}
            )

        registration_trend.reverse()

        active_inactive = [
            {
                "name": "Active",
                "count": active_users,
                "percentage": (
                    round(active_users / total_users * 100, 1) if total_users > 0 else 0
                ),
            },
            {
                "name": "Inactive",
                "count": total_users - active_users,
                "percentage": (
                    round((total_users - active_users) / total_users * 100, 1)
                    if total_users > 0
                    else 0
                ),
            },
        ]

        cursor = await db.execute(
            "SELECT COUNT(*) as total FROM scripts WHERE is_global = 1"
        )
        global_scripts = (await cursor.fetchone())["total"]

        cursor = await db.execute(
            "SELECT COUNT(*) as total FROM scripts WHERE is_global = 0"
        )
        user_scripts = (await cursor.fetchone())["total"]

        cursor = await db.execute("SELECT COUNT(*) as total FROM script_execution_logs")
        total_executions = (await cursor.fetchone())["total"]

        cursor = await db.execute(
            """
            SELECT 
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) as success,
                SUM(CASE WHEN status NOT IN ('pending','completed') THEN 1 ELSE 0 END) as failed
            FROM script_execution_logs
            """
        )
        exec_row = await cursor.fetchone()
        success_exec = exec_row["success"] or 0
        failed_exec = exec_row["failed"] or 0

        cursor = await db.execute(
            """
            SELECT COUNT(*) as completed 
            FROM script_execution_logs 
            WHERE status = 'completed' OR execution_end IS NOT NULL
        """
        )
        completed_executions = (await cursor.fetchone())["completed"]

        cursor = await db.execute(
            """
            SELECT COUNT(*) as pending 
            FROM script_execution_logs 
            WHERE status = 'pending' AND execution_end IS NULL
        """
        )
        pending_executions = (await cursor.fetchone())["pending"]

        seven_days_ago = (today - timedelta(days=7)).strftime("%Y-%m-%d")
        cursor = await db.execute(
            """
            SELECT date(execution_start) as date, COUNT(*) as count 
            FROM script_execution_logs 
            WHERE date(execution_start) >= ? 
            GROUP BY date(execution_start) 
            ORDER BY date(execution_start)
        """,
            [seven_days_ago],
        )
        execution_data = await cursor.fetchall()

        execution_date_counts = {row["date"]: row["count"] for row in execution_data}
        execution_trend = []

        for i in range(7):
            date_key = (today - timedelta(days=i)).strftime("%Y-%m-%d")
            execution_trend.append(
                {"date": date_key, "count": execution_date_counts.get(date_key, 0)}
            )
        execution_trend.reverse()

        script_types = [
            {
                "name": "Global Scripts",
                "count": global_scripts,
                "percentage": (
                    round(global_scripts / (global_scripts + user_scripts) * 100, 1)
                    if (global_scripts + user_scripts) > 0
                    else 0
                ),
            },
            {
                "name": "User Scripts",
                "count": user_scripts,
                "percentage": (
                    round(user_scripts / (global_scripts + user_scripts) * 100, 1)
                    if (global_scripts + user_scripts) > 0
                    else 0
                ),
            },
        ]

        execution_status = [
            {
                "name": "Completed",
                "count": completed_executions,
                "percentage": (
                    round(completed_executions / total_executions * 100, 1)
                    if total_executions > 0
                    else 0
                ),
            },
            {
                "name": "Pending",
                "count": pending_executions,
                "percentage": (
                    round(pending_executions / total_executions * 100, 1)
                    if total_executions > 0
                    else 0
                ),
            },
            {
                "name": "Failed",
                "count": failed_exec,
                "percentage": (
                    round(failed_exec / total_executions * 100, 1)
                    if total_executions > 0
                    else 0
                ),
            },
        ]

        daily_active = []
        for i in range(7):
            day = today - timedelta(days=i)
            start = (day - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
            day_str = day.strftime("%Y-%m-%d")
            cur2 = await db.execute(
                """
                SELECT COUNT(*) as cnt FROM user 
                WHERE last_ping >= ?
                """,
                [start],
            )
            cnt = (await cur2.fetchone())["cnt"]
            daily_active.append({"date": day_str, "active": cnt})
        daily_active.reverse()

        top_scripts_rows = await (
            await db.execute(
                """
                SELECT s.name, COUNT(l.id) as runs
                FROM script_execution_logs l
                JOIN scripts s ON s.id = l.script_id
                GROUP BY l.script_id
                ORDER BY runs DESC
                LIMIT 10
                """
            )
        ).fetchall()
        top_scripts = [dict(r) for r in top_scripts_rows]

        recent_exec_rows = await (
            await db.execute(
                """
                SELECT s.name, l.status, l.execution_start, l.execution_end, l.client_id
                FROM script_execution_logs l
                JOIN scripts s ON s.id = l.script_id
                ORDER BY l.execution_start DESC
                LIMIT 10
                """
            )
        ).fetchall()
        recent_executions = [dict(r) for r in recent_exec_rows]

        avg_exec_per_active = (
            round(success_exec / active_users, 2) if active_users > 0 else 0
        )

    return await render_template(
        "statistics.html",
        active_page="statistics",
        system_stats=system_stats,
        total_users=total_users,
        active_users=active_users,
        country_stats=country_stats,
        registration_trend=registration_trend,
        active_inactive=active_inactive,
        script_types=script_types,
        execution_status=execution_status,
        execution_trend=execution_trend,
        total_executions=total_executions,
        global_scripts=global_scripts,
        user_scripts=user_scripts,
        daily_active=daily_active,
        top_scripts=top_scripts,
        recent_executions=recent_executions,
        avg_exec_per_active=avg_exec_per_active,
    )


def register_statistics_routes(app):
    """Register statistics routes with the app"""
    app.register_blueprint(statistics_bp)
    return app
