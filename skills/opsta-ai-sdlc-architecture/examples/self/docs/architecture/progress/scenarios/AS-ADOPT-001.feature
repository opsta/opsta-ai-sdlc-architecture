# Acceptance scenario: the contract for what "works" means for the steps it tags (journey J1, blueprint-adopt).
# Owner: maintainer (the skill's maintainer). DRAFTED BY THE AI AGENT on 2026-11-30: the project owner reviews
# the scenario. Every later change is reviewed like code: a CI run records this file's sha256, so editing it voids
# old runs. Runner: tests/acceptance/test_adopt_journey.py in the maintainers' build of
# https://github.com/opsta/opsta-ai-sdlc-architecture (pytest, no AI, no network, not shipped in the skill); its
# JUnit testcases carry <property name="scenario" value="AS-ADOPT-001"/>.
@AS-ADOPT-001
Feature: AS-ADOPT-001 a team adopts the skill in a new repository

  @J1.S2 @J1.S3 @J1.S4
  Scenario: the required set passes the checker
    Given a new git repository and the skill's scripts
    When the skill's templates/ are copied into architecture/
    Then architecture_check.py check reports errors for the unfilled templates
    When the required set for the small profile is filled in, with a draw.io reading copy of the blueprint
    Then architecture_check.py check reports 0 errors

  @J1.S5 @J1.S6 @J1.S7
  Scenario: progress is set up, proven by a CI run and drawn
    Given the folder above with progress/progress.yaml tracking every blueprint step and this scenario file
    When progress_check.py runs
    Then it reports 0 errors and no step works
    When a local run's passing JUnit result of this scenario is ingested
    Then no step works
    When a CI run's passing JUnit result of this scenario is ingested
    Then every step this scenario tags carries the run with this file's sha256
    And progress_check.py computes works for exactly those steps
    When progress_report.py --overlay runs
    Then the overlay colours the boxes of the working steps as works and the others as not proven
    And the reading copy is unchanged
