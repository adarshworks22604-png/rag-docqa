import sys
from sqlalchemy import select, text
from app.db import SessionLocal
from app.models import User

EMAIL = "adarshworks220604@gmail.com"  # the account you sign in with at localhost:5173

db = SessionLocal()
user = db.scalar(select(User).where(User.email == EMAIL))
if user is None:
    sys.exit(f"No user with email {EMAIL}")

if len(sys.argv) < 2:
    rows = db.execute(text(
        "select d.filename, d.status, count(c.id) from documents d "
        "left join chunks c on c.document_id = d.id "
        "where d.user_id = :u group by d.id order by d.id"), {"u": user.id}).all()
    for r in rows:
        print(r)
else:
    rows = db.execute(text(
        "select c.content from chunks c join documents d on d.id = c.document_id "
        "where d.user_id = :u and d.filename = :f order by c.id"),
        {"u": user.id, "f": sys.argv[1]}).all()
    for i, r in enumerate(rows):
        print(f"--- chunk {i} ---\n{r[0][:600]}\n")