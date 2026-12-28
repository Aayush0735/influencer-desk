"""Create the first administrator: python -m app.create_admin you@company.com"""

import getpass
import sys

from app.database.session import session_scope
from app.models import User
from app.utils.security import hash_password

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    password = getpass.getpass("Password (12+ characters): ")
    if len(password) < 12:
        raise SystemExit("Password is too short")
    with session_scope() as db:
        db.add(User(email=sys.argv[1].lower(), full_name="Administrator", role="admin", password_hash=hash_password(password)))
    print("Administrator created")
