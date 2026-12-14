from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from app.schemas import ChatRequest
from app.services.stream import stream_graph_response

router = APIRouter()


@router.post("/api/v1/chat/stream")
async def chat_stream(request: Request, body: ChatRequest):
    return StreamingResponse(
        stream_graph_response(request, body),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
