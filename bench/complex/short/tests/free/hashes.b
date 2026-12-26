id(t) = hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]
both(a b)
  h = hashlib.new("sha1" a.encode())
  h.update(b.encode())
  h.hexdigest()
text(x)
  try
    hashlib.md5(x)
  except TypeError as e
    return str(e)
  "ok"
? id("abc") == "ba7816bf8f01"
? both("ab" "c") == "a9993e364706816aba3e25717850c26c9cd0d89d"
? text("abc") == "Strings must be encoded before hashing"
? sum(hashlib.sha256("abc".encode()).digest()) == 3730
? hashlib.md5("".encode()).hexdigest() == "d41d8cd98f00b204e9800998ecf8427e"
? hashlib.sha1("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa".encode()).hexdigest() == "c1c8bbdc22796e28c0e15163d20899b65621d65a"
? hashlib.sha256("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa".encode()).hexdigest() == "b35439a4ac6f0948b6d6f9e3c6af0f5f590ce20f1bde7090ef7970686ec6738a"
? hashlib.sha224("é€😀".encode()).hexdigest() == "7c8d8679d4fa8f5dbe89ed588b8707fea9c2bc12d85b29eab0a6c715"
? hashlib.sha384("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa".encode()).hexdigest() == "3c37955051cb5c3026f94d551d5b5e2ac38d572ae4e07172085fed81f8466b8f90dc23a8ffcdea0b8d8e58e8fdacc80a"
? hashlib.sha512("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa".encode()).hexdigest() == "c01d080efd492776a1c43bd23dd99d0a2e626d481e16782e75d54c2503b5dc32bd05f0f1ba33e568b88fd2d970929b719ecbb152f58f130a407c8830604b70ca"
