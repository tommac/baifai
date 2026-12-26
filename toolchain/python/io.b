class m__StringIO
  __init__(self, initial_value='', newline='\n')
    self.parts = [initial_value or '']; self.pos = 0; self.end = len(self.parts[0]); self.closed = False
  open_(self)
    if self.closed: raise ValueError('I/O operation on closed file')
  getvalue(self)
    self.open_()
    if len(self.parts) > 1: self.parts = [''.join(self.parts)]
    self.parts[0]
  write(self, s)
    self.open_()
    if not isinstance(s, str): raise TypeError('string argument expected, got ' + repr(type(s).__name__))
    if not s: return 0
    if self.pos == self.end: self.parts.append(s)
    else
      t = self.getvalue().ljust(self.pos, '\0')
      self.parts = [t[:self.pos] + s + t[self.pos + len(s):]]
    self.pos += len(s); self.end = max(self.end, self.pos)
    len(s)
  writelines(self, xs)
    for x in xs: self.write(x)
  read(self, size=-1)
    a = self.pos; t = self.getvalue()
    self.pos = max(a, self.end) if size is None or size < 0 else max(a, min(self.end, a + size))
    t[a:self.pos]
  readline(self, size=-1)
    t = self.getvalue(); i = t.find('\n', self.pos)
    n = (i + 1 if i >= 0 else self.end) - self.pos
    self.read(max(0, n if size is None or size < 0 else min(n, size)))
  readlines(self, hint=-1) = list(self)
  __iter__(self) = self
  __next__(self)
    s = self.readline()
    if not s: raise StopIteration
    s
  seek(self, pos, whence=0)
    self.open_()
    if whence == 0 and pos < 0: raise ValueError('Negative seek position ' + str(pos))
    if whence and pos: raise OSError("Can't do nonzero cur-relative seeks")
    self.pos = pos if whence == 0 else self.pos if whence == 1 else self.end
    self.pos
  tell(self) = self.pos
  truncate(self, size=None)
    n = self.pos if size is None else size
    self.parts = [self.getvalue()[:n]]; self.end = len(self.parts[0])
    n
  flush(self) = None
  close(self): self.closed = True
  readable(self) = True
  writable(self) = True
  seekable(self) = True
  __enter__(self)
    self.open_()
    self
  __exit__(self, *a): self.closed = True
