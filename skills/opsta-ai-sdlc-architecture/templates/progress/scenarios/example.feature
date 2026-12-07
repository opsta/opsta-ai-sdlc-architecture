# Acceptance scenario: the contract for what "works" means for the steps it tags.
# A human owns this file and reviews every change like code; the AI that writes the feature never writes its
# scenario alone. A CI run records this file's sha256 (scenario_sha256): edit the file and old runs stop counting.
# Tags: @AS-<id> names the scenario (the id a run cites); @J<n>.S<n> names each step it proves.
@AS-J2-001
Feature: AS-J2-001 a change reaches production
  @J2.S1 @J2.S2 @J2.S3 @J2.S4 @J2.S5
  Scenario: a reviewed change is merged
    Given a developer asks for a one-line change
    When the pull request is opened
    Then the checks run and report on the pull request
    And a reviewer other than the author approves before the merge

  @J2.S6 @J2.S7
  Scenario: the merged commit is live
    Given the change above is merged
    When the pipeline deploys the merged commit
    Then the new version answers in production within 15 minutes
    And the developer is told it is live
