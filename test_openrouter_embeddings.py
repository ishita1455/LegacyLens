#!/usr/bin/env python3
"""
Test script to check if OpenRouter supports embeddings API.
"""
import os
import httpx
from dotenv import load_dotenv

load_dotenv()

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")

def test_openrouter_embeddings():
    """Test if OpenRouter supports embeddings endpoint."""
    
    if not OPENROUTER_API_KEY:
        print("❌ ERROR: OPENROUTER_API_KEY not found in .env file")
        print("Please set OPENROUTER_API_KEY in your .env file")
        return False
    
    # Test 1: Check if OpenRouter API key is valid
    print("🔍 Testing OpenRouter API key...")
    print(f"   Key: {OPENROUTER_API_KEY[:20]}...{OPENROUTER_API_KEY[-10:]}")
    
    # Test 2: Try the embeddings endpoint
    print("\n🧪 Testing embeddings endpoint...")
    
    url = "https://openrouter.ai/api/v1/embeddings"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    
    # Try with a common embedding model that might be supported
    test_models = [
        "openai/text-embedding-3-small",
        "openai/text-embedding-ada-002",
        "text-embedding-3-small",
        "text-embedding-ada-002",
    ]
    
    for model in test_models:
        print(f"\n   Trying model: {model}")
        
        payload = {
            "model": model,
            "input": "test embedding query",
        }
        
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.post(url, json=payload, headers=headers)
                
                if response.status_code == 200:
                    data = response.json()
                    if "data" in data and len(data["data"]) > 0:
                        embedding_dim = len(data["data"][0]["embedding"])
                        print(f"   ✅ SUCCESS! Model '{model}' works!")
                        print(f"   📊 Embedding dimension: {embedding_dim}")
                        print(f"   💰 Usage: {data.get('usage', {})}")
                        return True
                else:
                    print(f"   ❌ Status {response.status_code}: {response.text[:200]}")
        
        except Exception as e:
            print(f"   ❌ Error: {str(e)[:200]}")
    
    print("\n❌ RESULT: OpenRouter does not support embeddings with your account")
    print("\n📋 You'll need a dedicated OpenAI API key for embeddings.")
    print("   Get one at: https://platform.openai.com/api-keys")
    print("   Cost: ~$0.02 per 1M tokens (very cheap)")
    
    return False


def check_openai_models_list():
    """Check what models are available via OpenRouter."""
    print("\n\n🔍 Checking available OpenRouter models...")
    
    if not OPENROUTER_API_KEY:
        return
    
    url = "https://openrouter.ai/api/v1/models"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
    }
    
    try:
        with httpx.Client(timeout=30.0) as client:
            response = client.get(url, headers=headers)
            
            if response.status_code == 200:
                data = response.json()
                models = data.get("data", [])
                
                # Look for embedding models
                embedding_models = [
                    m for m in models 
                    if "embedding" in m.get("id", "").lower()
                ]
                
                if embedding_models:
                    print(f"\n✅ Found {len(embedding_models)} embedding models:")
                    for model in embedding_models[:5]:
                        print(f"   - {model.get('id')}")
                else:
                    print("\n❌ No embedding models found in OpenRouter catalog")
                    print(f"   Total models available: {len(models)}")
            else:
                print(f"❌ Failed to fetch models: {response.status_code}")
    
    except Exception as e:
        print(f"❌ Error fetching models: {e}")


if __name__ == "__main__":
    print("=" * 60)
    print("OpenRouter Embeddings Compatibility Test")
    print("=" * 60)
    
    success = test_openrouter_embeddings()
    
    # Also check the models list
    check_openai_models_list()
    
    print("\n" + "=" * 60)
    if success:
        print("✅ RESULT: You can use OpenRouter for embeddings!")
        print("\nAdd to your .env file:")
        print("EMBEDDING_API_KEY=" + OPENROUTER_API_KEY)
        print("EMBEDDING_BASE_URL=https://openrouter.ai/api/v1")
        print("EMBEDDING_MODEL=openai/text-embedding-3-small")
    else:
        print("❌ RESULT: You need a separate OpenAI API key")
        print("\nSteps to get one:")
        print("1. Go to: https://platform.openai.com/signup")
        print("2. Add payment method (minimum $5)")
        print("3. Create API key at: https://platform.openai.com/api-keys")
        print("4. Add to .env:")
        print("   EMBEDDING_API_KEY=sk-proj-YOUR_KEY_HERE")
        print("   EMBEDDING_BASE_URL=https://api.openai.com/v1")
        print("   EMBEDDING_MODEL=text-embedding-3-small")
    print("=" * 60)
