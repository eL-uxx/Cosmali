import aiosqlite
from config import DATABASE


async def get_users(
    offset, limit, sort_by=None, order=None, search_term=None, include_blacklisted=False
):
    """Get paginated and sorted users from the database"""
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row

        if include_blacklisted:
            query = "SELECT * FROM user WHERE is_blacklisted = 1"
        else:
            query = "SELECT * FROM user WHERE (is_blacklisted = 0 OR is_blacklisted IS NULL) AND pcname NOT LIKE 'PENDING_DELETION_%'"
        params = []

        if search_term:
            query += " AND (pcname LIKE ? OR ip_address LIKE ? OR country LIKE ? OR hwid LIKE ? OR hostname LIKE ?)"
            search_pattern = f"%{search_term}%"
            params.extend(
                [
                    search_pattern,
                    search_pattern,
                    search_pattern,
                    search_pattern,
                    search_pattern,
                ]
            )

        if sort_by and order:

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
            if sort_by in allowed_columns and order in ["asc", "desc"]:
                query += f" ORDER BY {sort_by} {order}"

        query += " LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        async with db.execute(query, params) as cursor:
            users = await cursor.fetchall()

    return [dict(user) for user in users]


async def get_user_count(search_term=None, include_blacklisted=False):
    """Get total number of users in the database"""
    async with aiosqlite.connect(DATABASE) as db:
        search_pattern = f"%{search_term}%" if search_term else None

        if include_blacklisted:
            base_condition = "is_blacklisted = 1"
        else:
            base_condition = "(is_blacklisted = 0 OR is_blacklisted IS NULL) AND pcname NOT LIKE 'PENDING_DELETION_%'"

        if search_term:
            query = f"""
                SELECT COUNT(*) FROM user
                WHERE {base_condition}
                AND (pcname LIKE ? OR ip_address LIKE ? OR country LIKE ? OR hwid LIKE ? OR hostname LIKE ?)
            """
            async with db.execute(
                query,
                [
                    search_pattern,
                    search_pattern,
                    search_pattern,
                    search_pattern,
                    search_pattern,
                ],
            ) as cursor:
                count = await cursor.fetchone()
        else:
            async with db.execute(
                f"SELECT COUNT(*) FROM user WHERE {base_condition}"
            ) as cursor:
                count = await cursor.fetchone()

    return count[0]  # type: ignore


async def fetch_users_for_map():
    """Fetch user location + context data for map display.

    We purposefully include last_ping & ip_address so the UI can derive
    an 'activity status' without another round-trip.
    If some columns are missing in older DBs, we silently ignore them.
    """
    async with aiosqlite.connect(DATABASE) as db:
        db.row_factory = aiosqlite.Row
        try:
            async with db.execute("PRAGMA table_info(user)") as cursor:
                cols = [row[1] for row in await cursor.fetchall()]  # type: ignore
        except Exception:
            cols = []

        base_cols = ["pcname", "latitude", "longitude", "country"]
        optional_cols = [
            c for c in ["ip_address", "last_ping", "hostname"] if c in cols
        ]
        selected_cols = base_cols + optional_cols
        col_sql = ", ".join(selected_cols)

        query = f"SELECT {col_sql} FROM user"
        async with db.execute(query) as cursor:
            users = await cursor.fetchall()

    result = [dict(user) for user in users]
    return result
