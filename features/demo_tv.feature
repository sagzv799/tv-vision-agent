Feature: Demo TV navigation
  Runs against the built-in simulated TV, so no device or model is needed.

  Scenario: Open the Search screen from the home row
    Given the demo TV is on the home screen
    When I move right to "Search"
    And I press OK
    Then the "SEARCH" screen is shown
