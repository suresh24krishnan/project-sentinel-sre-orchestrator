import os
import sys
from dotenv import load_dotenv

def check_env():
    """Verify all Elite Project Sentinel requirements are met."""
    required_keys = [
        "OPENAI_API_KEY", 
        "JIRA_URL", 
        "JIRA_EMAIL", 
        "JIRA_API_TOKEN", 
        "JIRA_PROJECT_KEY"
    ]
    
    missing = [key for key in required_keys if not os.getenv(key)]
    
    if missing:
        print(f"❌ CRITICAL ERROR: Missing environment variables: {', '.join(missing)}")
        print("Please check your .env file before proceeding.")
        return False
    return True

if __name__ == "__main__":
    load_dotenv()
    
    print("🛡️ Project Sentinel Elite Engine: Initializing...")
    
    if check_env():
        print("✅ Environment Verified.")
        print("🚀 Launching Sentinel GUI...")
        # os.system is fine, but using sys.executable ensures it uses the correct venv
        os.system(f"{sys.executable} -m streamlit run gui.py")
    else:
        print("🛑 Initialization Failed.")