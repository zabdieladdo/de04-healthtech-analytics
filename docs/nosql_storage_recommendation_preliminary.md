# HealthTech — Storage Recommendation

To: Dr Mensah
From: Data Engineering
Date: 3 December 2026
Status: Preliminary — before performance testing

## Recommendation

I recommend retaining PostgreSQL and creating
a separate set of reporting tables within
the existing database rather than moving
reporting to MongoDB. This approach should
support HealthTech's reporting requirements
without introducing another database system
to maintain.

HealthTech's patient visits, diagnoses,
procedures, providers and billing records
are closely connected. Management needs to
examine these relationships to understand
patient activity, readmissions and revenue,
while retaining the flexibility to answer
new questions.

PostgreSQL allows us to combine these records
without repeatedly storing the same
information. However, the recommendation
requires additional reporting tables,
scheduled updates, storage space and an
engineer responsible for maintaining
data accuracy.

MongoDB would be a suitable alternative
for storing individual patient questionnaires
with varying fields, particularly when the
main requirement is to retrieve each
questionnaire as a complete record rather
than compare information across many records.

I have not yet verified whether the proposed
reporting layer meets acceptable response
times at three times the current data volume.
I recommend confirming performance and
reporting accuracy before approving the
design for operational use.
