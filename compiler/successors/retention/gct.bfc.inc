fn gct(I I I)->I ~ 0:
  (if (== (@old $1) false) $1
    (let ((n (@raw.ld8 (@fwd $1)))) (if (!= n 0) n
        (if (| (< $2 3) (== (@g 272) 0)) (@gctn $0 $1 $2)
          (let ((k (bxor (@raw.ld8 $1) (bxor (@raw.ld8 (wadd $1 8)) (@raw.ld8 (wadd $1 16)))))
                (p (wadd (@g 272) (wmul (band (bxor k (ushr k 14)) 4095) 16)))
                (old (@raw.ld8 p)) (typ (wadd p 8))
                (hit (if (& (@old old) (== (@raw.ld8 typ) $0))
                       (if (== (@raw.cmp old $1 (wmul $2 8)) 0) (@raw.ld8 (@fwd old)) 0) 0)))
            (if (!= hit 0)
              (let ((_put (@raw.st8 (@fwd $1) hit))) hit)
              (let ((copy (@gctn $0 $1 $2)) (_a (@raw.st8 p $1)) (_b (@raw.st8 typ $0))) copy)))))))
