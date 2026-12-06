"""Ishga tushirish: python run.py  (ishlab chiqish)  |  gunicorn 'run:app' (ishlab chiqarish)"""
import os

from testify import create_app
from testify.bot import start_bot

app = create_app()
if app.config["BOT_POLLING"]:
    start_bot(app)  # long polling bitta jarayonda ishlashi shart (gunicorn --workers 1)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False, threaded=True)
