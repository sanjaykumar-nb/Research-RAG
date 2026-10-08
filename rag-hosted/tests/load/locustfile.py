"""Load testing with Locust."""
import random
import json
from locust import HttpUser, task, between, events
from locust.exception import RescheduleTask


class RAGUser(HttpUser):
    """Simulated RAG platform user."""
    
    wait_time = between(1, 3)  # Wait 1-3 seconds between tasks
    
    def on_start(self):
        """Called when a user starts."""
        self.token = None
        self.project_id = None
        self.conversation_id = None
        self._register_and_login()
    
    def _register_and_login(self):
        """Register and login to get auth token."""
        email = f"loadtest_{random.randint(1000, 9999)}@example.com"
        password = "loadtest123"
        
        # Register
        response = self.client.post("/api/v1/auth/register", json={
            "email": email,
            "password": password,
            "full_name": f"Load Test User {random.randint(1, 100)}",
        })
        
        if response.status_code == 201:
            data = response.json()
            self.token = data["access_token"]
            self.client.headers.update({"Authorization": f"Bearer {self.token}"})
            self._create_project()
        else:
            # Try login if user exists
            response = self.client.post("/api/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            if response.status_code == 200:
                data = response.json()
                self.token = data["access_token"]
                self.client.headers.update({"Authorization": f"Bearer {self.token}"})
                self._get_projects()
            else:
                raise RescheduleTask()
    
    def _create_project(self):
        """Create a test project."""
        response = self.client.post("/api/v1/projects", json={
            "name": f"Load Test Project {random.randint(1, 1000)}",
            "description": "Project for load testing",
            "domain": "general",
        })
        
        if response.status_code == 201:
            self.project_id = response.json()["id"]
    
    def _get_projects(self):
        """Get existing projects."""
        response = self.client.get("/api/v1/projects")
        if response.status_code == 200:
            projects = response.json()
            if projects:
                self.project_id = projects[0]["id"]
    
    @task(10)
    def query_rag(self):
        """Query the RAG system."""
        if not self.project_id:
            return
        
        queries = [
            "What is the main topic of the documents?",
            "Summarize the key points.",
            "What are the important entities mentioned?",
            "Explain the technical details.",
            "What are the main conclusions?",
        ]
        
        response = self.client.post("/api/v1/query", json={
            "query": random.choice(queries),
            "project_id": self.project_id,
            "mode": "hybrid",
            "top_k": 5,
            "conversation_id": self.conversation_id,
        })
        
        if response.status_code == 200:
            data = response.json()
            self.conversation_id = data.get("conversation_id")
        elif response.status_code == 401:
            # Token expired, re-authenticate
            self._register_and_login()
    
    @task(3)
    def search_only(self):
        """Search without LLM generation."""
        if not self.project_id:
            return
        
        response = self.client.post("/api/v1/query/search", json={
            "query": random.choice([
                "technical specifications",
                "legal terms",
                "code examples",
                "financial data",
            ]),
            "project_id": self.project_id,
            "mode": "hybrid",
            "top_k": 10,
        })
        
        if response.status_code == 401:
            self._register_and_login()
    
    @task(2)
    def list_conversations(self):
        """List conversations for project."""
        if not self.project_id:
            return
        
        response = self.client.get(f"/api/v1/query/conversations?project_id={self.project_id}")
        
        if response.status_code == 401:
            self._register_and_login()
    
    @task(1)
    def get_conversation_history(self):
        """Get messages for current conversation."""
        if not self.conversation_id:
            return
        
        response = self.client.get(
            f"/api/v1/query/conversations/{self.conversation_id}/messages"
        )
        
        if response.status_code == 401:
            self._register_and_login()
    
    @task(1)
    def create_conversation(self):
        """Create a new conversation."""
        if not self.project_id:
            return
        
        response = self.client.post("/api/v1/query/conversations", json={
            "project_id": self.project_id,
            "title": f"Load Test Conversation {random.randint(1, 1000)}",
            "mode": "hybrid",
        })
        
        if response.status_code == 201:
            self.conversation_id = response.json()["id"]
        elif response.status_code == 401:
            self._register_and_login()
    
    @task(1)
    def health_check(self):
        """Check health endpoint."""
        self.client.get("/health")


class DocumentUploadUser(HttpUser):
    """User that uploads documents."""
    
    wait_time = between(5, 15)
    
    def on_start(self):
        """Authenticate and get project."""
        self.token = None
        self.project_id = None
        self._authenticate()
    
    def _authenticate(self):
        """Authenticate user."""
        email = f"uploader_{random.randint(1000, 9999)}@example.com"
        password = "upload123"
        
        # Try register first
        response = self.client.post("/api/v1/auth/register", json={
            "email": email,
            "password": password,
            "full_name": "Document Uploader",
        })
        
        if response.status_code == 201:
            self.token = response.json()["access_token"]
        else:
            # Try login
            response = self.client.post("/api/v1/auth/login", json={
                "email": email,
                "password": password,
            })
            if response.status_code == 200:
                self.token = response.json()["access_token"]
            else:
                raise RescheduleTask()
        
        self.client.headers.update({"Authorization": f"Bearer {self.token}"})
        self._create_project()
    
    def _create_project(self):
        """Create project for uploads."""
        response = self.client.post("/api/v1/projects", json={
            "name": f"Upload Project {random.randint(1, 1000)}",
            "description": "Project for document upload testing",
            "domain": "general",
        })
        
        if response.status_code == 201:
            self.project_id = response.json()["id"]
    
    @task
    def upload_document(self):
        """Upload a document."""
        if not self.project_id:
            return
        
        # Get presigned URL
        response = self.client.post("/api/v1/documents/presign", json={
            "project_id": self.project_id,
            "filename": f"document_{random.randint(1, 1000)}.txt",
            "content_type": "text/plain",
            "size_bytes": 1024,
        })
        
        if response.status_code != 200:
            if response.status_code == 401:
                self._authenticate()
            return
        
        presign_data = response.json()
        upload_url = presign_data["upload_url"]
        document_id = presign_data["document_id"]
        r2_key = presign_data["r2_key"]
        
        # Upload to presigned URL
        content = f"Test document content. " * 100
        headers = {"Content-Type": "text/plain"}
        
        # Use httpx directly for presigned URL upload
        import httpx
        with httpx.Client() as client:
            upload_response = client.put(upload_url, content=content, headers=headers)
        
        if upload_response.status_code in [200, 201]:
            # Confirm upload
            self.client.post("/api/v1/documents/confirm", json={
                "document_id": document_id,
                "project_id": self.project_id,
            })
        elif upload_response.status_code == 401:
            self._authenticate()


# Event handlers for metrics collection
@events.request.add_listener
def on_request(request_type, name, response_time, response_length, exception, **kwargs):
    """Log request metrics."""
    if exception:
        print(f"FAIL: {request_type} {name} - {exception}")
    else:
        print(f"OK: {request_type} {name} - {response_time:.0f}ms")


@events.test_start.add_listener
def on_test_start(environment, **kwargs):
    """Called when test starts."""
    print("Load test starting...")


@events.test_stop.add_listener
def on_test_stop(environment, **kwargs):
    """Called when test stops."""
    print("Load test completed.")
    # Print summary stats
    stats = environment.stats
    print(f"Total requests: {stats.total.num_requests}")
    print(f"Failures: {stats.total.num_failures}")
    print(f"Avg response time: {stats.total.avg_response_time:.0f}ms")
    print(f"95th percentile: {stats.total.get_response_time_percentile(0.95):.0f}ms")