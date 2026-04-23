import os
import subprocess
import time
import unittest

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
os.environ["SE_CACHE_PATH"] = os.path.join(BASE_DIR, ".selenium-cache")
os.makedirs(os.environ["SE_CACHE_PATH"], exist_ok=True)

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


APP_URL = "http://127.0.0.1:5000"


class LeaveManagementSeleniumTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        cls.server = subprocess.Popen(
            ["python", "app.py"],
            cwd=BASE_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        cls.driver = None
        start = time.time()
        while time.time() - start < 20:
            try:
                options = Options()
                options.add_argument("--headless=new")
                options.add_argument("--window-size=1440,1200")
                cls.driver = webdriver.Edge(options=options)
                break
            except WebDriverException:
                time.sleep(1)
        if cls.driver is None:
            cls.server.terminate()
            raise unittest.SkipTest("Microsoft Edge WebDriver is not available in this environment.")

        wait_start = time.time()
        while time.time() - wait_start < 20:
            try:
                cls.driver.get(APP_URL + "/login")
                if "Leave Management System" in cls.driver.title:
                    return
            except WebDriverException:
                time.sleep(1)
        raise RuntimeError("Flask server did not become ready in time.")

    @classmethod
    def tearDownClass(cls):
        if cls.driver:
            cls.driver.quit()
        if getattr(cls, "server", None):
            cls.server.terminate()
            try:
                cls.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.server.kill()

    def test_employee_can_submit_leave_request(self):
        driver = self.driver
        wait = WebDriverWait(driver, 10)

        driver.get(APP_URL + "/login")
        driver.find_element(By.NAME, "username").send_keys("aditya@office.local")
        driver.find_element(By.NAME, "password").send_keys("employee123")
        driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()

        wait.until(EC.presence_of_element_located((By.NAME, "leave_type")))
        driver.find_element(By.NAME, "leave_type").send_keys("Casual")
        driver.find_element(By.NAME, "start_date").send_keys("2026-04-24")
        driver.find_element(By.NAME, "end_date").send_keys("2026-04-25")
        driver.find_element(By.CSS_SELECTOR, "button[type='submit']").click()

        wait.until(EC.presence_of_element_located((By.TAG_NAME, "table")))
        self.assertIn("Leave request submitted.", driver.page_source)
        self.assertIn("Casual", driver.page_source)


if __name__ == "__main__":
    unittest.main()
