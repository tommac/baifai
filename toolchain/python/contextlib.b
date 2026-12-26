class m__ContextDecorator:
    def _recreate_cm(self): return self
    def __call__(self, f):
        def inner(*a, **k):
            with self._recreate_cm(): return f(*a, **k)
        return functools.wraps(f)(inner)
class m__AbstractContextManager:
    def __enter__(self): return self
    def __exit__(self, t, v, tb): return None
class m___GeneratorContextManager(m__ContextDecorator):
    def __init__(self, f, a, k): self.func, self.args, self.kwds = f, a, k; self.gen = f(*a, **k)
    def _recreate_cm(self): return m___GeneratorContextManager(self.func, self.args, self.kwds)
    def __enter__(self):
        try: return next(self.gen)
        except StopIteration: pass
        raise RuntimeError("generator didn't yield")
    def __exit__(self, t, v, tb):
        if t is None:
            try: next(self.gen)
            except StopIteration: return False
            self.gen.close()
            raise RuntimeError("generator didn't stop")
        try: self.gen.throw(v)
        except StopIteration as e: return e is not v
        except BaseException as e:
            if e is v or isinstance(v, StopIteration) and e.__cause__ is v: return False
            raise
        self.gen.close()
        raise RuntimeError("generator didn't stop after throw()")
def m__contextmanager(f):
    def helper(*a, **k): return m___GeneratorContextManager(f, a, k)
    return functools.wraps(f)(helper)
class m__suppress:
    def __init__(self, *ts): self._ts = ts
    def __enter__(self): return None
    def __exit__(self, t, v, tb): return t is not None and issubclass(t, self._ts)
class m__closing:
    def __init__(self, thing): self.thing = thing
    def __enter__(self): return self.thing
    def __exit__(self, t, v, tb): self.thing.close()
class m__nullcontext:
    def __init__(self, enter_result=None): self.enter_result = enter_result
    def __enter__(self): return self.enter_result
    def __exit__(self, t, v, tb): return None
