"""Central Visual State Controller for the AI Receptionist.

Owns the visual display lifecycle, state versioning, request deduplication,
monotonic ordering, and ACK/NACK confirmation handshake with the frontend.
"""

import time
import uuid
from enum import Enum
from typing import Optional, Dict, Any, Callable, Awaitable
from pydantic import BaseModel, Field
from catalogue import catalogue, Product, CatalogueImage


class VisualMode(str, Enum):
    HIDDEN = "HIDDEN"
    SHOWCASE_OPEN = "SHOWCASE_OPEN"
    IMAGE_EXPANDED = "IMAGE_EXPANDED"


class RequestStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"


class VisualActionType(str, Enum):
    SHOW_PRODUCT = "SHOW_PRODUCT"
    UPDATE_IMAGE = "UPDATE_IMAGE"
    EXPAND_IMAGE = "EXPAND_IMAGE"
    BACK_TO_SHOWCASE = "BACK_TO_SHOWCASE"
    CLOSE_SHOWCASE = "CLOSE_SHOWCASE"
    NO_ACTION = "NO_ACTION"


class VisualProposal(BaseModel):
    action: VisualActionType
    product_id: Optional[str] = None
    image_id: Optional[str] = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    reason: Optional[str] = None


class VisualContext(BaseModel):
    product_id: Optional[str] = None
    product_name: Optional[str] = None
    product_name_urdu: Optional[str] = None
    image_id: Optional[str] = None
    image_title: Optional[str] = None
    image_url: Optional[str] = None
    image_description: Optional[str] = None
    has_image: bool = False
    verified_description: Optional[str] = None
    verified_description_urdu: Optional[str] = None


class VisualState(BaseModel):
    mode: VisualMode = VisualMode.HIDDEN
    requested_context: Optional[VisualContext] = None
    displayed_context: Optional[VisualContext] = None
    state_version: int = 0
    active_request_id: Optional[str] = None
    request_status: RequestStatus = RequestStatus.CONFIRMED
    last_updated_at: float = Field(default_factory=time.time)
    display_confirmed_at: Optional[float] = None


class VisualStateController:
    """Central authority controlling visual state transitions and client sync."""

    def __init__(self, broadcast_fn: Optional[Callable[[Dict[str, Any]], None]] = None):
        self._broadcast = broadcast_fn
        self.session_id: str = str(uuid.uuid4())
        self.state: VisualState = VisualState()
        self._on_display_confirmed_hook: Optional[Callable[[VisualContext], Awaitable[None]]] = None
        self._explanation_pending_lock: bool = False

    def set_broadcast_fn(self, fn: Callable[[Dict[str, Any]], None]):
        self._broadcast = fn

    def set_display_confirmed_hook(self, hook: Callable[[VisualContext], Awaitable[None]]):
        self._on_display_confirmed_hook = hook

    def reset_session(self):
        """Called when a new visitor arrives."""
        self.session_id = str(uuid.uuid4())
        self.state.mode = VisualMode.HIDDEN
        self.state.requested_context = None
        self.state.displayed_context = None
        self.state.state_version += 1
        self.state.active_request_id = None
        self.state.request_status = RequestStatus.CONFIRMED
        self.state.last_updated_at = time.time()
        self.state.display_confirmed_at = None
        self._explanation_pending_lock = False

        if self._broadcast:
            self._broadcast({
                "type": "visual_action",
                "action": "CLOSE_SHOWCASE",
                "mode": VisualMode.HIDDEN.value,
                "request_id": str(uuid.uuid4()),
                "state_version": self.state.state_version,
                "session_id": self.session_id,
                "product": None,
                "image": None,
            })

    def handle_proposal(self, proposal: VisualProposal) -> Optional[Dict[str, Any]]:
        """Validates and applies a proposal from the Visual Agent."""
        action = proposal.action
        if action == VisualActionType.NO_ACTION:
            return None

        # Filter out low-confidence proposals
        if proposal.confidence < 0.65:
            return None

        now = time.time()
        target_product: Optional[Product] = None
        target_image: Optional[CatalogueImage] = None

        if action in (VisualActionType.SHOW_PRODUCT, VisualActionType.UPDATE_IMAGE):
            prod_id = proposal.product_id
            # If update_image without product_id, use current requested/displayed product
            if not prod_id and self.state.displayed_context:
                prod_id = self.state.displayed_context.product_id

            if not prod_id or not catalogue.validate_ids(prod_id):
                return None

            target_product = catalogue.get_product(prod_id)
            if not target_product:
                return None

            target_image = target_product.get_image(proposal.image_id)

            req_ctx = VisualContext(
                product_id=target_product.product_id,
                product_name=target_product.product_name,
                product_name_urdu=target_product.product_name_urdu,
                image_id=target_image.image_id if target_image else None,
                image_title=target_image.title if target_image else None,
                image_url=target_image.relative_path if target_image and target_image.is_available else None,
                image_description=target_image.description if target_image else None,
                has_image=bool(target_image and target_image.is_available),
                verified_description=target_product.verified_description,
                verified_description_urdu=target_product.verified_description_urdu,
            )

            # Monotonic versioning & unique request ID
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.requested_context = req_ctx
            self.state.request_status = RequestStatus.PENDING
            self.state.mode = VisualMode.SHOWCASE_OPEN
            self.state.last_updated_at = now

            event = {
                "type": "visual_action",
                "action": action.value,
                "mode": VisualMode.SHOWCASE_OPEN.value,
                "request_id": request_id,
                "state_version": self.state.state_version,
                "session_id": self.session_id,
                "product": {
                    "product_id": target_product.product_id,
                    "product_name": target_product.product_name,
                    "product_name_urdu": target_product.product_name_urdu,
                    "category": target_product.category,
                    "verified_description": target_product.verified_description,
                    "verified_description_urdu": target_product.verified_description_urdu,
                    "has_image": req_ctx.has_image,
                },
                "image": {
                    "image_id": req_ctx.image_id,
                    "title": req_ctx.image_title,
                    "url": req_ctx.image_url,
                    "description": req_ctx.image_description,
                    "is_available": req_ctx.has_image,
                } if req_ctx.image_id else None
            }

            if self._broadcast:
                self._broadcast(event)
            return event

        elif action == VisualActionType.EXPAND_IMAGE:
            if self.state.mode != VisualMode.SHOWCASE_OPEN or not self.state.displayed_context:
                return None
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.mode = VisualMode.IMAGE_EXPANDED
            self.state.last_updated_at = now

            event = {
                "type": "visual_action",
                "action": action.value,
                "mode": VisualMode.IMAGE_EXPANDED.value,
                "request_id": request_id,
                "state_version": self.state.state_version,
                "session_id": self.session_id,
            }
            if self._broadcast:
                self._broadcast(event)
            return event

        elif action == VisualActionType.BACK_TO_SHOWCASE:
            if self.state.mode != VisualMode.IMAGE_EXPANDED:
                return None
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.mode = VisualMode.SHOWCASE_OPEN
            self.state.last_updated_at = now

            event = {
                "type": "visual_action",
                "action": action.value,
                "mode": VisualMode.SHOWCASE_OPEN.value,
                "request_id": request_id,
                "state_version": self.state.state_version,
                "session_id": self.session_id,
            }
            if self._broadcast:
                self._broadcast(event)
            return event

        elif action == VisualActionType.CLOSE_SHOWCASE:
            if self.state.mode == VisualMode.HIDDEN:
                return None
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.mode = VisualMode.HIDDEN
            self.state.requested_context = None
            self.state.displayed_context = None
            self.state.last_updated_at = now

            event = {
                "type": "visual_action",
                "action": action.value,
                "mode": VisualMode.HIDDEN.value,
                "request_id": request_id,
                "state_version": self.state.state_version,
                "session_id": self.session_id,
            }
            if self._broadcast:
                self._broadcast(event)
            return event

        return None

    async def handle_ack(self, ack_data: Dict[str, Any]) -> bool:
        """Processes frontend visual_ack confirming an image has loaded."""
        req_id = ack_data.get("request_id")
        ver = ack_data.get("state_version")
        sess = ack_data.get("session_id")
        status = ack_data.get("status", "loaded")

        # 1. Reject responses from previous visitor sessions
        if sess and sess != self.session_id:
            return False

        # 2. Reject stale versions
        if ver is None or ver < self.state.state_version:
            return False

        # 3. Reject mismatched request IDs
        if req_id != self.state.active_request_id:
            return False

        # 4. Reject duplicate acks
        if self.state.request_status == RequestStatus.CONFIRMED:
            return False

        # Update confirmed context
        self.state.request_status = RequestStatus.CONFIRMED
        self.state.display_confirmed_at = time.time()
        self.state.displayed_context = self.state.requested_context

        # Trigger Response Agent explanation hook if set
        if self._on_display_confirmed_hook and self.state.displayed_context and not self._explanation_pending_lock:
            self._explanation_pending_lock = True
            try:
                await self._on_display_confirmed_hook(self.state.displayed_context)
            finally:
                self._explanation_pending_lock = False

        return True

    def handle_nack(self, nack_data: Dict[str, Any]) -> bool:
        """Processes frontend visual_nack reporting an image load failure."""
        req_id = nack_data.get("request_id")
        ver = nack_data.get("state_version")
        sess = nack_data.get("session_id")

        if sess and sess != self.session_id:
            return False
        if ver is None or ver < self.state.state_version:
            return False
        if req_id != self.state.active_request_id:
            return False

        self.state.request_status = RequestStatus.FAILED
        # Keep the previously confirmed displayed context intact if still on screen
        return True
