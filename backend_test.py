import requests
import sys
import json
from datetime import datetime
import time

class FactProofAPITester:
    def __init__(self, base_url="https://factchecker.example.com"):
        self.base_url = base_url
        self.tests_run = 0
        self.tests_passed = 0
        self.fact_check_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, timeout=30):
        """Run a single API test"""
        url = f"{self.base_url}/{endpoint}"
        headers = {'Content-Type': 'application/json'}

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            start_time = time.time()
            
            if method == 'GET':
                response = requests.get(url, headers=headers, timeout=timeout)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, timeout=timeout)
            
            end_time = time.time()
            response_time = end_time - start_time

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code} (Response time: {response_time:.2f}s)")
                try:
                    response_data = response.json()
                    print(f"   Response keys: {list(response_data.keys()) if isinstance(response_data, dict) else 'Non-dict response'}")
                    return True, response_data
                except:
                    return True, response.text
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                print(f"   Response: {response.text[:200]}...")
                return False, {}

        except requests.exceptions.Timeout:
            print(f"❌ Failed - Request timed out after {timeout}s")
            return False, {}
        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_health_check(self):
        """Test health check endpoint"""
        success, response = self.run_test(
            "Health Check",
            "GET",
            "api/health",
            200
        )
        
        if success and isinstance(response, dict):
            print(f"   Services status:")
            services = response.get('services', {})
            for service, status in services.items():
                status_icon = "✅" if status else "❌"
                print(f"     {status_icon} {service}: {status}")
        
        return success

    def test_fact_check_basic(self):
        """Test basic fact-checking with sample text"""
        sample_text = "The COVID-19 pandemic started in 2019. The iPhone was invented by Steve Jobs in 2007. The Earth is the third planet from the Sun."
        
        success, response = self.run_test(
            "Basic Fact Check",
            "POST",
            "api/fact-check",
            200,
            data={
                "text": sample_text,
                "title": "Test Fact Check"
            },
            timeout=60  # Longer timeout for fact-checking
        )
        
        if success and isinstance(response, dict):
            self.fact_check_id = response.get('id')
            print(f"   Fact-check ID: {self.fact_check_id}")
            print(f"   Facts analyzed: {len(response.get('facts', []))}")
            print(f"   Overall confidence: {response.get('overall_confidence', 0):.2f}")
            print(f"   Processing time: {response.get('processing_time', 0):.2f}s")
            print(f"   Sources checked: {response.get('sources_count', 0)}")
            
            # Check individual facts
            facts = response.get('facts', [])
            for i, fact in enumerate(facts[:3]):  # Show first 3 facts
                print(f"   Fact {i+1}: {fact.get('status', 'unknown')} ({fact.get('confidence', 0):.2f} confidence)")
        
        return success

    def test_fact_check_empty_text(self):
        """Test fact-checking with empty text (should fail)"""
        success, response = self.run_test(
            "Empty Text Fact Check (Should Fail)",
            "POST",
            "api/fact-check",
            422,  # Validation error expected
            data={
                "text": "",
                "title": "Empty Test"
            }
        )
        return not success  # We expect this to fail, so success means the test passed

    def test_fact_check_long_text(self):
        """Test fact-checking with text exceeding limit"""
        long_text = "This is a test. " * 500  # Should exceed 5000 char limit
        
        success, response = self.run_test(
            "Long Text Fact Check (Should Fail)",
            "POST",
            "api/fact-check",
            422,  # Validation error expected
            data={
                "text": long_text,
                "title": "Long Text Test"
            }
        )
        return not success  # We expect this to fail

    def test_get_fact_check_by_id(self):
        """Test retrieving a specific fact-check result"""
        if not self.fact_check_id:
            print("⚠️  Skipping - No fact-check ID available")
            return True
        
        success, response = self.run_test(
            "Get Fact Check by ID",
            "GET",
            f"api/fact-check/{self.fact_check_id}",
            200
        )
        
        if success and isinstance(response, dict):
            print(f"   Retrieved fact-check: {response.get('id', 'unknown')}")
            print(f"   Title: {response.get('title', 'No title')}")
        
        return success

    def test_get_nonexistent_fact_check(self):
        """Test retrieving a non-existent fact-check (should fail)"""
        fake_id = "nonexistent-id-12345"
        
        success, response = self.run_test(
            "Get Non-existent Fact Check (Should Fail)",
            "GET",
            f"api/fact-check/{fake_id}",
            404
        )
        return not success  # We expect this to fail

    def test_list_fact_checks(self):
        """Test listing recent fact-check results"""
        success, response = self.run_test(
            "List Fact Checks",
            "GET",
            "api/fact-checks?limit=5",
            200
        )
        
        if success and isinstance(response, dict):
            results = response.get('results', [])
            print(f"   Found {len(results)} fact-check results")
            for i, result in enumerate(results[:3]):  # Show first 3
                print(f"   Result {i+1}: {result.get('title', 'No title')} ({result.get('timestamp', 'No timestamp')})")
        
        return success

    def test_api_integration_status(self):
        """Test if external API integrations are working"""
        print(f"\n🔍 Testing API Integration Status...")
        
        # This is tested through the health endpoint
        success, response = self.run_test(
            "API Integration Check",
            "GET",
            "api/health",
            200
        )
        
        if success and isinstance(response, dict):
            services = response.get('services', {})
            api_services = ['gemini', 'serpapi', 'brave_search']
            
            working_apis = 0
            for service in api_services:
                if services.get(service, False):
                    working_apis += 1
                    print(f"   ✅ {service.upper()} API: Working")
                else:
                    print(f"   ❌ {service.upper()} API: Not configured or failing")
            
            print(f"   📊 {working_apis}/{len(api_services)} external APIs working")
            
            # Database check
            if services.get('database', False):
                print(f"   ✅ MongoDB: Connected")
            else:
                print(f"   ❌ MongoDB: Not connected")
        
        return success

def main():
    print("🚀 Starting FactProof API Testing...")
    print("=" * 60)
    
    tester = FactProofAPITester()
    
    # Run all tests
    tests = [
        tester.test_health_check,
        tester.test_api_integration_status,
        tester.test_fact_check_basic,
        tester.test_fact_check_empty_text,
        tester.test_fact_check_long_text,
        tester.test_get_fact_check_by_id,
        tester.test_get_nonexistent_fact_check,
        tester.test_list_fact_checks,
    ]
    
    for test in tests:
        try:
            test()
        except Exception as e:
            print(f"❌ Test {test.__name__} crashed: {str(e)}")
    
    # Print final results
    print("\n" + "=" * 60)
    print(f"📊 FINAL RESULTS:")
    print(f"   Tests run: {tester.tests_run}")
    print(f"   Tests passed: {tester.tests_passed}")
    print(f"   Success rate: {(tester.tests_passed/tester.tests_run*100):.1f}%" if tester.tests_run > 0 else "No tests run")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed!")
        return 0
    else:
        print("⚠️  Some tests failed - check logs above")
        return 1

if __name__ == "__main__":
    sys.exit(main())