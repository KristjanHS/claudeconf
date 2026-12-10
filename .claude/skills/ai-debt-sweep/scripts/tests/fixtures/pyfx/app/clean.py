import logging

from app.b import VALUE

log = logging.getLogger(__name__)


def chunks(xs, n):
    return [xs[i : i + n] for i in range(0, len(xs), n)]


def batched(cur, ids):
    for part in chunks(ids, 50):
        cur.execute("select * from t where id = any(%s) limit 50", part)


def safe(f):
    try:
        return f()
    except ValueError:
        log.warning("bad")
        return None


def h(x=dict()):
    return (x, VALUE)


def only(x, on):
    return x if on else 0


only(1, True)
only(2, True)
