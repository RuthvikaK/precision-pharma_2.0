from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv
from agents.orchestrator import OrchestratorAgent
from agents.results_chatbot import ResultsChatbot
from typing import Dict, Optional

# Load environment variables from .env file
load_dotenv()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

orc = OrchestratorAgent()
chatbot = ResultsChatbot()

# Store the last analysis result for chatbot context
last_analysis_result = {}

class Req(BaseModel):
    drug: str
    indication: str
    use_gpu: bool = True

class ChatRequest(BaseModel):
    question: str
    context: Optional[Dict] = None

class ChatResponse(BaseModel):
    answer: str
    success: bool = True

@app.post("/analyze")
async def analyze(r: Req):
    global last_analysis_result
    
    try:
        result = orc.run(r.drug, r.indication, r.use_gpu)
        
        # Only set chatbot context if analysis succeeded
        if result and isinstance(result, dict):
            # Store result for chatbot context
            last_analysis_result = result
            last_analysis_result['drug'] = r.drug
            last_analysis_result['indication'] = r.indication
            
            # Try to set chatbot context, but don't fail if it errors
            try:
                chatbot.set_context(last_analysis_result)
            except Exception as chat_error:
                print(f"Warning: Could not set chatbot context: {chat_error}")
                # Continue anyway - the main analysis should still work
        
        return result
        
    except Exception as e:
        print(f"Analysis error: {str(e)}")
        import traceback
        traceback.print_exc()
        raise

@app.post("/chat")
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Chat endpoint for asking questions about analysis results
    """
    try:
        # If context is provided in request, use it
        if request.context:
            chatbot.set_context(request.context)
        elif not last_analysis_result:
            return ChatResponse(
                answer="No analysis results available. Please run a drug analysis first.",
                success=False
            )
        
        # Get response from chatbot
        answer = chatbot.ask(request.question)
        
        return ChatResponse(answer=answer, success=True)
    
    except Exception as e:
        return ChatResponse(
            answer=f"Error: {str(e)}",
            success=False
        )

@app.post("/chat/clear")
async def clear_chat():
    """Clear chat history but keep context"""
    chatbot.clear_history()
    return {"message": "Chat history cleared"}

@app.get("/chat/context")
async def get_context():
    """Get current analysis context"""
    return {
        "has_context": bool(last_analysis_result),
        "drug": last_analysis_result.get("drug", None),
        "indication": last_analysis_result.get("indication", None)
    }