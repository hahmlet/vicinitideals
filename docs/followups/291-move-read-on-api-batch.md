# 291. Move reads on the API batch tier instead of the subscription

Offered 2026-12-18 (Steph asked whether the post-scan reading suits the monthly API credit's batch use).

What: after a scan, the lots that changed colour are read by Opus agents on the subscription (flats-move-reader,
opus/high). The rel20 read covered 243 gained + 111 lost greens one by one, plus ~750 R/Y moves by group.
The proposal is to run that reading through the API Message Batches tier, paid from the monthly API credit (item 217).

How it would work: batch requests are single-shot (no tool loop), so each lot needs its own packet built
on 137 first. The packet holds the lot row (reasons, if_signed_reasons, measurements), the drawn plan (as
numbers plus an image), the cited code passages (path#line text) and the rulings.yaml entries for the place.
That is one request per lot, and the verdicts are merged back into a read.md. The card-readings lane (12-10,
1,633 cards, $27.59) is the precedent for this shape.

Cost sketch (prices from the API reference 12-18; re-check before running): Opus 5.5 is $4/$20 per MTok,
and batch is half that. At ~30k input + ~3k output per lot, that is ~$0.10/lot, so ~$35 for a rel20-sized read.
Sonnet 5.5 is about half again.

Trade-offs: it takes reading load off the weekly subscription cap. Batch results can take up to 24 h
(usually far less), which adds wait to the release path. The packet builder is new build work, and the reader
loses the freedom to fetch more evidence mid-read, so packets must carry enough. A reader that cannot
decide must say so, and those lots go to a subscription agent.

Keep Opus for gained greens (the false-GREEN guard). Lost greens and group checks could try Sonnet after a
side-by-side against a subscription read.

Status: OFFERED, waiting on Steph's yes.
