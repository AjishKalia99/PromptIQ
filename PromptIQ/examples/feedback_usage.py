#!/usr/bin/env python3
"""Example usage of the PromptIQ feedback system.

This script demonstrates how to use the feedback API to store and retrieve
user feedback for prompt classifications.
"""

import requests
import json
from datetime import datetime

# Configuration
API_BASE_URL = "http://localhost:8000"  # Adjust to your server URL
FEEDBACK_ENDPOINT = f"{API_BASE_URL}/feedback"


def store_feedback_example():
    """Example of storing feedback."""
    print("=== Storing Feedback Examples ===")
    
    # Example feedback entries
    feedback_examples = [
        {
            "session_id": "session_001",
            "user_id": "alice_smith",
            "prompt": "How do I implement a neural network in Python?",
            "classification": "programming",
            "user_wanted_classification": "technical_tutorial"
        },
        {
            "session_id": "session_002",
            "user_id": "bob_jones",
            "prompt": "What is the weather like today?",
            "classification": "technical",
            "user_wanted_classification": "general_question"
        },
        {
            "session_id": "session_003",
            "user_id": "alice_smith",
            "prompt": "Explain machine learning algorithms",
            "classification": "educational",
            "user_wanted_classification": "educational"  # This one is correct
        }
    ]
    
    for i, feedback in enumerate(feedback_examples, 1):
        try:
            response = requests.post(
                f"{FEEDBACK_ENDPOINT}/store",
                json=feedback,
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code == 200:
                print(f"✓ Feedback {i} stored successfully")
                print(f"  Session: {feedback['session_id']}")
                print(f"  User: {feedback['user_id']}")
                print(f"  Classification: {feedback['classification']} -> {feedback['user_wanted_classification']}")
            else:
                print(f"✗ Failed to store feedback {i}: {response.text}")
                
        except requests.exceptions.RequestException as e:
            print(f"✗ Network error storing feedback {i}: {e}")
        
        print()


def retrieve_feedback_examples():
    """Example of retrieving feedback in various ways."""
    print("=== Retrieving Feedback Examples ===")
    
    try:
        # Get all feedback (paginated)
        print("1. Getting all feedback (first 10 entries):")
        response = requests.get(f"{FEEDBACK_ENDPOINT}/list?limit=10")
        if response.status_code == 200:
            feedback_list = response.json()
            print(f"   Found {len(feedback_list)} entries")
            for fb in feedback_list[:3]:  # Show first 3
                print(f"   - {fb['user_id']}: {fb['prompt'][:50]}...")
        
        print()
        
        # Get feedback for specific user
        print("2. Getting feedback for user 'alice_smith':")
        response = requests.get(f"{FEEDBACK_ENDPOINT}/user/alice_smith")
        if response.status_code == 200:
            user_feedback = response.json()
            print(f"   Found {len(user_feedback)} entries for alice_smith")
            for fb in user_feedback:
                print(f"   - Session {fb['session_id']}: {fb['classification']} -> {fb['user_wanted_classification']}")
        
        print()
        
        # Get feedback for specific session
        print("3. Getting feedback for session 'session_001':")
        response = requests.get(f"{FEEDBACK_ENDPOINT}/session/session_001")
        if response.status_code == 200:
            session_feedback = response.json()
            print(f"   Found {len(session_feedback)} entries for session_001")
            for fb in session_feedback:
                print(f"   - User {fb['user_id']}: {fb['prompt'][:30]}...")
        
        print()
        
    except requests.exceptions.RequestException as e:
        print(f"✗ Network error retrieving feedback: {e}")


def get_feedback_stats():
    """Example of getting feedback statistics."""
    print("=== Feedback Statistics ===")
    
    try:
        response = requests.get(f"{FEEDBACK_ENDPOINT}/stats")
        if response.status_code == 200:
            stats = response.json()
            
            print(f"Total feedback entries: {stats['total_feedback']}")
            print(f"Accuracy: {stats['accuracy']['correct']}/{stats['accuracy']['total']} "
                  f"({stats['accuracy']['accuracy_percentage']}%)")
            
            print("\nClassification distribution:")
            for dist in stats['classification_distribution']:
                print(f"  - {dist['classification']}: {dist['count']} entries")
            
            if stats['top_misclassifications']:
                print("\nTop misclassifications:")
                for misc in stats['top_misclassifications'][:5]:
                    print(f"  - {misc['classification']} -> {misc['user_wanted_classification']}: {misc['count']} times")
            
        else:
            print(f"✗ Failed to get stats: {response.text}")
            
    except requests.exceptions.RequestException as e:
        print(f"✗ Network error getting stats: {e}")
    
    print()


def main():
    """Main example function."""
    print("PromptIQ Feedback API Usage Examples")
    print("====================================")
    print(f"API Base URL: {API_BASE_URL}")
    print(f"Current time: {datetime.now()}")
    print()
    
    # Store some example feedback
    store_feedback_example()
    
    # Retrieve feedback in different ways
    retrieve_feedback_examples()
    
    # Get statistics
    get_feedback_stats()
    
    print("Examples completed!")
    print("\nTo integrate feedback storage into your application:")
    print("1. Import: from backend.feedback import FeedbackTracker, feedback_router, set_tracker")
    print("2. Initialize: tracker = FeedbackTracker()")
    print("3. Set tracker: set_tracker(tracker)")
    print("4. Include router: app.include_router(feedback_router)")


if __name__ == "__main__":
    main()