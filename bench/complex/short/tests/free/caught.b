!b caught
bare(x)
  try
    need x
  except Exception
    return True
  False
told(x)
  try
    need x > 1 "too small"
  except ValueError as e
    return str(e)
  x
sure(x)
  try
    assert x
  except AssertionError
    return "a"
  "b"
least(x)
  need x > 1
  x
bad(f *a)
  try
    f(*a)
  except Exception as e
    return type(e).__name__
  False
other(x)
  try
    need x
  except KeyError
    return 1
  2
? bare(0) == True
? bare(1) == False
? told(0) == "too small"
? told(5) == 5
? sure(0) == "a"
? sure(1) == "b"
? bad(least 0) == "ValueError"
? bad(least 2) == False
? [x for x in [0 1 2 3] if not bad(least x)] == [2 3]
? least(0) fails "line 21: a need is not met"
? other(0) fails "line 31: a need is not met"
? other(3) == 2
