@tv
Feature: Example app smoke test
  A template for any TV app. Copy this file into features/tv/, then change the key paths
  to match your app. Run it with:
    pytest tests/bdd --tv-serial <device-ip>:5555 --tv-app <package> -v -s

  Scenario: Start a video from the app's menu
    Given the app under test is freshly launched
    When I press "BACK, LEFT x3"
    And I press "DOWN x2, OK"
    And I press "RIGHT, OK"
    Then a video is playing full screen

  Scenario: Open search
    Given the app under test is freshly launched
    When I press "UP, OK"
    Then the screen shows "a search box or an on-screen keyboard"
