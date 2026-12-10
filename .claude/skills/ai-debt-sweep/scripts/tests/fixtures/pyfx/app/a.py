import time
from typing import Any, cast

import dateutil
import yaml

from app import b
from app.b import not_there
from app.core import _impl

DEBUG = False


def fetch(cur, ids, t=time.time()):
    for i in ids:
        cur.execute("select * from t where id = %s", i)
    try:
        return cast(int, b.VALUE)
    except Exception:
        return None


def check(x: int) -> Any:
    if isinstance(x, int):
        return x
    return 0


def uniq(xs):
    out = []
    for x in xs:
        if x not in out:
            out.append(x)
    return out


def go(x, loud):
    return (x, loud, dateutil, yaml, not_there, _impl)


go(1, True)
go(2, False)
