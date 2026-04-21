from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
import time

# Open Chrome automatically
driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()))
driver.get("http://localhost:5000")

print("="*40)
print("  Selenium Test: Inventory Stock Alert")
print("="*40)

# Test 1 - Page loaded
try:
    assert "Inventory" in driver.title
    print("✅ Test 1 PASS: Page loaded!")
except:
    print("❌ Test 1 FAIL: Page not loaded")

time.sleep(1)

# Test 2 - Empty message shown
try:
    body = driver.find_element(By.TAG_NAME, "body").text
    assert "No products" in body
    print("✅ Test 2 PASS: Empty message shown!")
except:
    print("❌ Test 2 FAIL: Empty message missing")

time.sleep(1)

# Test 3 - Add a product
try:
    driver.find_element(By.ID, "name").send_keys("Rice")
    driver.find_element(By.ID, "cat").send_keys("Grocery")
    driver.find_element(By.ID, "qty").send_keys("5")
    driver.find_element(By.ID, "min").send_keys("10")
    driver.find_element(By.TAG_NAME, "button").click()
    time.sleep(1)
    print("✅ Test 3 PASS: Product added!")
except:
    print("❌ Test 3 FAIL: Could not add product")

time.sleep(1)

# Test 4 - LOW STOCK badge visible
try:
    badge = driver.find_element(By.CLASS_NAME, "badge")
    assert badge.is_displayed()
    print("✅ Test 4 PASS: LOW STOCK badge visible!")
except:
    print("❌ Test 4 FAIL: Badge not found")

time.sleep(1)

# Test 5 - Alert banner visible
try:
    banner = driver.find_element(By.ID, "banner")
    assert banner.is_displayed()
    print("✅ Test 5 PASS: Alert banner visible!")
except:
    print("❌ Test 5 FAIL: Banner not visible")

print("="*40)
print("  All Tests Done!")
print("="*40)

time.sleep(3)
driver.quit()