# 407. The nightly broker clean-up job crashed on 2027-01-01

**Tags:** [Claude] [finance]

Seen 2027-01-01 06:54 UTC in the live worker's log: `app.tasks.oregon_elicense.broker_dedup_sweep` raised `MissingGreenlet` (a database call outside the async session) at 06:00 UTC. It merges duplicate brokers and does nothing when there are none, so it may crash only on a night with a duplicate. Earlier nights' logs were lost at the last deploy.

**Do:** reproduce with two duplicate brokers in a test, load the needed relation before use, add the test.
