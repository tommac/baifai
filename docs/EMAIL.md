# Email: no spam report, ever

This page binds every agent that sends mail for BAIFAI, by hand or by program.

One recipient who presses "Spam" can end sending for the whole domain and for everyone who shares its mail system. Mail providers count complaints as a share of what was sent. BAIFAI sends a few messages, so a single report is above every limit there is.

Signatures and DNS records show that a message is ours. They do not make it wanted. So the first question is never "will it arrive?" but "did this person ask for it?"

## Who may be written to

| Recipient | What they may get | Evidence needed |
|---|---|---|
| The operator, at the operator's own address | Status mail that the operator asked for, at most one summary a day for each job | The operator's request |
| Somebody who wrote to us | An answer in the same thread, about what they wrote | Their message. The mail system must not flag its sender as unverified: a forged sender means that the answer reaches a stranger |
| Somebody who asked for this kind of mail | Only that kind | Their own message, sent from that address, that asks for it |

**Nobody else.** If you cannot name the row and the evidence, do not send.

**For now the table is narrower** (the operator, December 30, 2026): apart from the operator, only somebody who signed in with GitHub at `account.baifai.dev`, chose emails there and then wrote to us from the address may get mail from `baifai.dev`. Somebody else who writes first gets an answer only after the operator has said yes to that answer.

In particular, send nothing to:

- a stranger, even one well-chosen person with a personal text. An invitation, a request to try something and a tip to the press are all unsolicited mail.
- an address found on a website, a profile, a commit, a paper or a dataset, or one that was bought, guessed or built from a pattern
- an address that somebody typed into a form, **not even to confirm it**. Bots type in other people's addresses, and the confirmation is then the spam.
- somebody who has not answered. No reminder and no second try.
- role addresses such as `postmaster@`, `abuse@`, `noc@` or `info@`, unless they wrote first
- more than one person at a time. No newsletter, no announcement, no Bcc.

Do not forward mail from strangers to an outside mailbox. Their spam then leaves under our name.

To reach a stranger, use a place that they opened for it, such as the issues or discussions of their project where its rules allow that. Give `hello@baifai.dev`, so that they can write first. The operator approves each of these too.

If the operator asks for a first email to a stranger, say that one report can close the mail account and name another way. Send it only after a second yes that names the person.

## Before every message

1. Name the row of the table and the evidence: the message that is answered, or the words of the request.
2. Have the operator's yes for this text to this person. Only mail to the operator needs none.
3. Copy the address from the person's own message. Search the mailbox for an earlier bounce, a complaint or a request to stop. One of these ends it.
4. Check that they will know who is writing, and why, from the sender and the subject alone.
5. Write plain text from a real name, with a subject that says what it is and a reply address that is read. Use full links to our own pages, no shortened ones. Leave out attachments and advertising that they did not ask for.
6. Send to one person, once, as `baifai.dev` only through the operator's mail system. If the outcome is unclear, look in the sent mail. Do not send again.

Any doubt means that it is not sent.

## Afterwards

- **It bounced:** never write to that address again.
- **They want no more mail, or show no interest:** never write again, not even to confirm that.
- **A spam report, or a pause by the mail system:** stop all mail at once, scheduled mail too, and tell the operator. Find the cause and remove it. Never go around a pause through another address, domain or service.

## Programs, servers and websites

Nothing in BAIFAI sends mail by itself, and no page asks for an address. Keep it so. A feature that sends mail needs its own decision by the operator, and all of this before its first message:

- The recipient proves the address by writing from it first.
- Every message that isn't a direct answer to something the recipient did has a visible unsubscribe link and the headers `List-Unsubscribe: <https://…>` and `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (RFC 8058). It takes effect at once; Google and Yahoo allow two days.
- It uses an address of its own, apart from personal mail.
- There are limits for each person and each day, and volume grows slowly.
- Bounces, complaints and unsubscribes go on a list that is checked before every send.
- The first complaint stops it without anybody's help.

## What the providers ask, and where we stand

Checked on December 30, 2026 against the live DNS and the pages below. Check again before any change to how mail is sent.

| Rule | Asked by | State |
|---|---|---|
| SPF passes | Google, Yahoo, AWS | In place, through the return address at `bounce.baifai.dev` |
| DKIM; Yahoo recommends a 2048-bit key | Google, Yahoo, AWS | In place, 2048 bits |
| DMARC, with the From domain aligned | Google and Yahoo, of bulk senders | In place, stricter than asked: `p=quarantine`, with reports |
| Forward and reverse DNS of the sending server; TLS | Google and Yahoo; TLS only Google | Amazon SES runs the sending servers |
| Spam reports below 0.1% (Google, AWS), never 0.3% (Google, Yahoo) | All three | **Our limit is zero** |
| Hard bounces below 2% | AWS | **Our limit is zero** |
| Mail only to people who asked for it, no bought lists | All three | The table above |
| Confirm an address before mailing it | All three | Stricter: the person writes first |
| One-click unsubscribe | Google and Yahoo, for marketing and subscribed mail | Not needed: we send none |
| No no-reply sender, no shortened links | AWS | The steps above |

The table covers what DNS and these pages show. It is no proof that a given message reaches the inbox, which each provider decides for itself.

Sources: Google's [sender guidelines](https://support.google.com/a/answer/81126) and [FAQ](https://support.google.com/a/answer/14229414), Yahoo's [best practices](https://senders.yahooinc.com/best-practices/) and [FAQ](https://senders.yahooinc.com/faqs/), and the Amazon SES [best practices](https://docs.aws.amazon.com/ses/latest/dg/best-practices.html) and [enforcement FAQ](https://docs.aws.amazon.com/ses/latest/dg/faqs-enforcement.html).
