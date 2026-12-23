# InsightGrid V1 Redis Acceptance

Prior backend regression: 402 passing tests, as reported
by the completed IG-V1-05E acceptance.

Native Redis acceptance and real Redis outage acceptance:
passed by the isolated IG-V1-05F/G qualification harness.

Redis image ID: sha256:71da9275c5f3fcb97d0fa0c8c5b36cc995327265420f17a04bfd544f458059f7

Evidence directory: D:\Backups\InsightGrid\IG-V1-05FG-20261223-194815-fefcb119f9f5

Native Redis evidence SHA-256: E1BE0563A71BEA14C2D338443AABC00D7E5CC90B8CF327D3E29C131140231827

Outage evidence SHA-256: 426F147B77663955BE3052191B2E12E5111803A4E1262B723FBEA6AEABBF7FA3

Qualified functionality includes typed cache storage,
real expiry, rolling provider quotas, cooldown extension,
distributed coalescing, lease ownership protection,
atomic publication and fail-closed outage behavior.

The disposable Redis container and network were removed.
Existing container inventory was preserved.

Application data routes remain inactive. No live external
provider calls were required.

Production persistence and live provider acceptance remain
to be qualified during deployment and release preparation.
