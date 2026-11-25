"""Central Visual State Controller for the AI Receptionist.

Maintains a global CURRENT_SCREEN_STATE dictionary as the single source of truth
for what is physically displayed on the stall screen, manages state versioning,
shown-product AND shown-image history (for sequential multi-image browsing within
a product or category), 30s auto-wipeout timer, and ACK/NACK confirmation.
"""

import asyncio
import time
import uuid
from enum import Enum
from typing import Optional, Dict, Any, Callable, Awaitable, List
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
    SHOW_NEXT_IMAGE = "SHOW_NEXT_IMAGE"
    EXPAND_IMAGE = "EXPAND_IMAGE"
    BACK_TO_SHOWCASE = "BACK_TO_SHOWCASE"
    CLOSE_SHOWCASE = "CLOSE_SHOWCASE"
    NO_ACTION = "NO_ACTION"


class VisualProposal(BaseModel):
    action: VisualActionType
    product_id: Optional[str] = None
    image_id: Optional[str] = None
    scope: str = "category"  # "product" or "category" for SHOW_NEXT_IMAGE
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    reason: Optional[str] = None


class VisualContext(BaseModel):
    product_id: Optional[str] = None
    product_name: Optional[str] = None
    product_name_urdu: Optional[str] = None
    category: Optional[str] = None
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


# =====================================================================================
# GLOBAL VISUAL CONTEXT (Single Source of Truth for the Live Response Agent)
# =====================================================================================
CURRENT_SCREEN_STATE: Dict[str, Any] = {
    "mode": VisualMode.HIDDEN.value,
    "product_id": None,
    "product_name": None,
    "product_name_urdu": None,
    "category": None,
    "image_id": None,
    "image_title": None,
    "image_description": None,
    "verified_description_urdu": None,
    "display_confirmed": False,
    "shown_products": [],
    "shown_images": [],
    "last_event_reason": "startup",
    "updated_at": time.time(),
}


def format_screen_state_prompt() -> str:
    """Formats CURRENT_SCREEN_STATE into a compact ground-truth notice for Gemini."""
    s = CURRENT_SCREEN_STATE
    shown = ", ".join(s["shown_products"]) if s["shown_products"] else "none"
    shown_imgs = ", ".join(s["shown_images"]) if s["shown_images"] else "none"
    if s["mode"] == VisualMode.HIDDEN.value or not s["product_id"]:
        return (
            f"[LIVE SCREEN STATE] Screen is currently EMPTY / HIDDEN (reason: {s['last_event_reason']}). "
            f"No product image is visible on screen right now. "
            f"Products shown in current tour: [{shown}] | Images shown in current tour: [{shown_imgs}]. "
            f"If the visitor asks to see one product, call `show_product(product_id)`; "
            f"if they ask for multiple samples or all products one by one, call `enqueue_tasks`."
        )
    img_detail = ""
    if s["image_title"] or s["image_description"]:
        img_detail = (
            f" | Displayed photo (image_id: '{s['image_id']}'): "
            f"{s['image_title'] or ''} — {s['image_description'] or ''}"
        )
    status_label = "CONFIRMED VISIBLE" if s["display_confirmed"] else "DISPATCHED TO SCREEN"
    return (
        f"[LIVE SCREEN STATE] Screen mode: {s['mode']} ({status_label}). "
        f"Currently showing on screen: '{s['product_name']}' / '{s['product_name_urdu']}' "
        f"(product_id: '{s['product_id']}', category: '{s['category']}'){img_detail}. "
        f"Products shown in current tour: [{shown}] | Images shown in current tour: [{shown_imgs}]. "
        f"CRITICAL: If the visitor asks for multiple samples or all products one by one, ALWAYS call `enqueue_tasks` "
        f"with sequential `show_image` / `show_next_image` tasks; for a single next image, call `show_next_image(scope=\"category\")`."
    )


class VisualStateController:
    """Central authority controlling visual state transitions and client sync."""

    def __init__(
        self,
        broadcast_fn: Optional[Callable[[Dict[str, Any]], None]] = None,
        auto_close_seconds: float = 30.0,
    ):
        self._broadcast = broadcast_fn
        self.auto_close_seconds = float(auto_close_seconds)
        self.session_id: str = str(uuid.uuid4())
        self.state: VisualState = VisualState()
        self.shown_products: List[str] = []
        self.shown_images: List[str] = []
        self._on_display_confirmed_hook: Optional[Callable[[VisualContext], Awaitable[None]]] = None
        self._on_state_changed_hook: Optional[Callable[[Dict[str, Any]], None]] = None
        self._explanation_pending_lock: bool = False
        self._auto_close_handle: Optional[asyncio.TimerHandle] = None
        self._sync_global_state("init")

    def set_broadcast_fn(self, fn: Callable[[Dict[str, Any]], None]):
        self._broadcast = fn

    def set_display_confirmed_hook(self, hook: Callable[[VisualContext], Awaitable[None]]):
        self._on_display_confirmed_hook = hook

    def set_state_changed_hook(self, hook: Callable[[Dict[str, Any]], None]):
        """Registers a callback fired whenever CURRENT_SCREEN_STATE changes."""
        self._on_state_changed_hook = hook

    def reset_shown_history(self):
        """Clears seen product/image lists when starting a fresh multi-product showcase tour."""
        self.shown_products.clear()
        self.shown_images.clear()
        self._sync_global_state("fresh_showcase_tour", notify_agent=False)

    def _sync_global_state(self, reason: str, notify_agent: bool = False):
        """Updates the global CURRENT_SCREEN_STATE dictionary and optionally notifies Gemini."""
        ctx = self.state.displayed_context or self.state.requested_context
        CURRENT_SCREEN_STATE.update({
            "mode": self.state.mode.value,
            "product_id": ctx.product_id if ctx else None,
            "product_name": ctx.product_name if ctx else None,
            "product_name_urdu": ctx.product_name_urdu if ctx else None,
            "category": ctx.category if ctx else None,
            "image_id": ctx.image_id if ctx else None,
            "image_title": ctx.image_title if ctx else None,
            "image_description": ctx.image_description if ctx else None,
            "verified_description_urdu": ctx.verified_description_urdu if ctx else None,
            "display_confirmed": bool(self.state.displayed_context is not None),
            "shown_products": list(self.shown_products),
            "shown_images": list(self.shown_images),
            "last_event_reason": reason,
            "updated_at": time.time(),
        })
        if notify_agent and self._on_state_changed_hook:
            try:
                self._on_state_changed_hook(dict(CURRENT_SCREEN_STATE))
            except Exception:
                pass

    def _cancel_auto_close_timer(self):
        if self._auto_close_handle is not None:
            self._auto_close_handle.cancel()
            self._auto_close_handle = None

    def _reset_auto_close_timer(self):
        """Starts or resets the strict 30-second auto-wipeout countdown."""
        self._cancel_auto_close_timer()
        try:
            loop = asyncio.get_running_loop()
            self._auto_close_handle = loop.call_later(
                self.auto_close_seconds,
                self._on_auto_close_timeout,
            )
        except RuntimeError:
            pass

    def _on_auto_close_timeout(self):
        self._auto_close_handle = None
        if self.state.mode != VisualMode.HIDDEN:
            print(
                f"\n[AUTO-TIMEOUT] {int(self.auto_close_seconds)}s display timer expired. "
                "Wiping out showcase & resetting visual context.",
                flush=True,
            )
            self.close_showcase(reason="auto_timeout_30s", notify_agent=True)

    def reset_session(self):
        """Called when a new visitor arrives."""
        self._cancel_auto_close_timer()
        self.session_id = str(uuid.uuid4())
        self.shown_products.clear()
        self.shown_images.clear()
        self.state.mode = VisualMode.HIDDEN
        self.state.requested_context = None
        self.state.displayed_context = None
        self.state.state_version += 1
        self.state.active_request_id = None
        self.state.request_status = RequestStatus.CONFIRMED
        self.state.last_updated_at = time.time()
        self.state.display_confirmed_at = None
        self._explanation_pending_lock = False
        self._sync_global_state("new_visitor_reset", notify_agent=False)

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

    def close_showcase(self, reason: str = "closed", notify_agent: bool = True):
        """Immediately closes showcase and clears active requested/displayed contexts."""
        self._cancel_auto_close_timer()
        if self.state.mode == VisualMode.HIDDEN:
            return
        self.state.state_version += 1
        request_id = str(uuid.uuid4())
        self.state.active_request_id = request_id
        self.state.mode = VisualMode.HIDDEN
        self.state.requested_context = None
        self.state.displayed_context = None
        self.state.last_updated_at = time.time()
        self._explanation_pending_lock = False
        self._sync_global_state(reason, notify_agent=notify_agent)

        if self._broadcast:
            self._broadcast({
                "type": "visual_action",
                "action": "CLOSE_SHOWCASE",
                "mode": VisualMode.HIDDEN.value,
                "request_id": request_id,
                "state_version": self.state.state_version,
                "session_id": self.session_id,
                "product": None,
                "image": None,
            })

    def _apply_product_and_image(
        self,
        action_name: str,
        target_product: Product,
        target_image: Optional[CatalogueImage],
        notify_agent: bool = False,
    ) -> Dict[str, Any]:
        """Commits a resolved (product, image) pair to state, history, and frontend."""
        now = time.time()
        target_image_id = target_image.image_id if target_image else None

        req_ctx = VisualContext(
            product_id=target_product.product_id,
            product_name=target_product.product_name,
            product_name_urdu=target_product.product_name_urdu,
            category=target_product.category,
            image_id=target_image_id,
            image_title=target_image.title if target_image else None,
            image_url=target_image.relative_path if target_image and target_image.is_available else None,
            image_description=target_image.description if target_image else None,
            has_image=bool(target_image and target_image.is_available),
            verified_description=target_product.verified_description,
            verified_description_urdu=target_product.verified_description_urdu,
        )

        if target_product.product_id in self.shown_products:
            self.shown_products.remove(target_product.product_id)
        self.shown_products.append(target_product.product_id)

        if target_image_id:
            if target_image_id in self.shown_images:
                self.shown_images.remove(target_image_id)
            self.shown_images.append(target_image_id)

        self.state.state_version += 1
        request_id = str(uuid.uuid4())
        self.state.active_request_id = request_id
        self.state.requested_context = req_ctx
        self.state.displayed_context = None
        self.state.request_status = RequestStatus.PENDING
        self.state.mode = VisualMode.SHOWCASE_OPEN
        self.state.last_updated_at = now
        self._sync_global_state(
            f"show_{target_product.product_id}:{target_image_id or 'none'}",
            notify_agent=notify_agent,
        )

        self._reset_auto_close_timer()

        event = {
            "type": "visual_action",
            "action": action_name,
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
            } if req_ctx.image_id else None,
        }

        if self._broadcast:
            self._broadcast(event)
        return event

    def handle_proposal(self, proposal: VisualProposal, notify_agent: bool = False) -> Optional[Dict[str, Any]]:
        """Validates and applies a visual action request."""
        action = proposal.action
        if action == VisualActionType.NO_ACTION:
            return None

        if proposal.confidence < 0.65:
            return None

        now = time.time()

        if action in (VisualActionType.SHOW_PRODUCT, VisualActionType.UPDATE_IMAGE):
            prod_id = proposal.product_id
            if not prod_id and (self.state.displayed_context or self.state.requested_context):
                active = self.state.displayed_context or self.state.requested_context
                prod_id = active.product_id

            if not prod_id or not catalogue.validate_ids(prod_id):
                return None

            target_product = catalogue.get_product(prod_id)
            if not target_product:
                return None

            target_image = target_product.get_unseen_image(
                self.shown_images,
                image_id=proposal.image_id,
                allow_fallback_cycle=True,
            )
            return self._apply_product_and_image(
                action_name=action.value,
                target_product=target_product,
                target_image=target_image,
                notify_agent=notify_agent,
            )

        elif action == VisualActionType.SHOW_NEXT_IMAGE:
            active_ctx = self.state.displayed_context or self.state.requested_context
            base_prod_id = proposal.product_id or (active_ctx.product_id if active_ctx else None)
            if not base_prod_id:
                return None

            nxt = catalogue.get_next_category_image(
                current_product_id=base_prod_id,
                shown_image_ids=self.shown_images,
                scope=proposal.scope or "category",
            )
            if not nxt:
                return None

            target_product, target_image, _ = nxt
            return self._apply_product_and_image(
                action_name=VisualActionType.SHOW_PRODUCT.value,
                target_product=target_product,
                target_image=target_image,
                notify_agent=notify_agent,
            )

        elif action == VisualActionType.EXPAND_IMAGE:
            active_ctx = self.state.displayed_context or self.state.requested_context
            if self.state.mode != VisualMode.SHOWCASE_OPEN or not active_ctx:
                return None
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.mode = VisualMode.IMAGE_EXPANDED
            self.state.last_updated_at = now
            self._sync_global_state("expand_image", notify_agent=notify_agent)
            self._reset_auto_close_timer()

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
            self._sync_global_state("back_to_showcase", notify_agent=notify_agent)
            self._reset_auto_close_timer()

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
            self._cancel_auto_close_timer()
            if self.state.mode == VisualMode.HIDDEN:
                return None
            self.state.state_version += 1
            request_id = str(uuid.uuid4())
            self.state.active_request_id = request_id
            self.state.mode = VisualMode.HIDDEN
            self.state.requested_context = None
            self.state.displayed_context = None
            self.state.last_updated_at = now
            self._sync_global_state("close_showcase", notify_agent=notify_agent)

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

        if sess and sess != self.session_id:
            return False
        if ver is None or ver < self.state.state_version:
            return False
        if req_id != self.state.active_request_id:
            return False
        if self.state.request_status == RequestStatus.CONFIRMED:
            return False

        self.state.request_status = RequestStatus.CONFIRMED
        self.state.display_confirmed_at = time.time()
        self.state.displayed_context = self.state.requested_context
        self._sync_global_state("display_confirmed", notify_agent=True)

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
        self._sync_global_state("display_failed", notify_agent=True)
        return True