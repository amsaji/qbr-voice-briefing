"""Plain-text executive voice briefing script builder."""

from __future__ import annotations

import re
from datetime import date

from src.loader import AccountData, OpenTicket

_PRIORITY_RANK = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}

_SPANISH_MONTHS = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

_ENGLISH_MONTHS = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

_SPANISH_PRIORITY = {
    "critical": "crítica",
    "high": "alta",
    "medium": "media",
    "low": "baja",
}

_EXPANSION_CANDIDATES: dict[str, tuple[str, ...]] = {
    "es": (
        "Purchase",
        "Project",
        "Marketing Automation",
        "eCommerce",
        "HR",
        "Documents",
    ),
    "en": (
        "Purchase",
        "Project",
        "Marketing Automation",
        "eCommerce",
        "HR",
        "Documents",
    ),
}

_EXPANSION_RATIONALE: dict[str, dict[str, str]] = {
    "es": {
        "Purchase": "Compras para conectar órdenes a proveedor con el inventario",
        "Project": "Proyectos para dar seguimiento a implementaciones y entregas",
        "Marketing Automation": "Automatización de marketing para activar campañas sobre el CRM",
        "eCommerce": "Comercio electrónico para abrir un canal digital integrado a ventas",
        "HR": "Recursos humanos para centralizar equipos y aprobaciones",
        "Documents": "Gestión documental para ordenar archivos de facturación y cierre",
    },
    "en": {
        "Purchase": "Purchase to connect supplier orders directly with inventory",
        "Project": "Project to track implementations and customer deliverables",
        "Marketing Automation": "Marketing Automation to run campaigns directly from CRM",
        "eCommerce": "eCommerce to open a digital channel tied to sales",
        "HR": "HR to centralize team operations and approvals",
        "Documents": "Documents to streamline invoicing and month-end files",
    },
}

_MARKDOWN_LINE_PREFIX_RE = re.compile(r"^\s*(?:[-*+•]+|\d+[.)])\s+")
_MARKDOWN_CHARS_RE = re.compile(r"[*_`#]+")
_HYPHEN_SEPARATOR_RE = re.compile(r"\s+-\s+")
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE00-\U0000FE0F"
    "]+"
)
_WHITESPACE_RE = re.compile(r"\s+")


def _sanitize_text(text: str) -> str:
    """Normalize text for TTS: remove markdown syntax, bullet prefixes, and emojis."""
    lines = [_MARKDOWN_LINE_PREFIX_RE.sub("", line) for line in text.splitlines()]
    joined = " ".join(lines)
    joined = _EMOJI_RE.sub("", joined)
    joined = _MARKDOWN_CHARS_RE.sub("", joined)
    joined = _HYPHEN_SEPARATOR_RE.sub(", ", joined)
    joined = _WHITESPACE_RE.sub(" ", joined).strip()
    return joined


def _ensure_period(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        return ""
    if cleaned[-1] in ".!?":
        return cleaned
    return f"{cleaned}."


def _lowercase_lead(text: str) -> str:
    """Lowercase the first character unless the text starts with an acronym."""
    cleaned = text.strip()
    if len(cleaned) >= 2 and cleaned[0].isupper() and not cleaned[1].isupper():
        return cleaned[0].lower() + cleaned[1:]
    return cleaned


def _format_date(target: date, language: str) -> str:
    if language == "en":
        return f"{_ENGLISH_MONTHS[target.month]} {target.day}, {target.year}"
    return f"{target.day} de {_SPANISH_MONTHS[target.month]} de {target.year}"


def _format_list(items: list[str], language: str) -> str:
    conjunction = "and" if language == "en" else "y"
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} {conjunction} {items[1]}"
    return f"{', '.join(items[:-1])} {conjunction} {items[-1]}"


def _pick_expansion_suggestions(modules: list[str], language: str) -> list[str]:
    active_lower = {module.strip().lower() for module in modules}
    suggestions: list[str] = []
    for candidate in _EXPANSION_CANDIDATES[language]:
        if candidate.lower() not in active_lower:
            suggestions.append(_EXPANSION_RATIONALE[language][candidate])
        if len(suggestions) == 2:
            break
    return suggestions


def _sort_tickets(tickets: list[OpenTicket]) -> list[OpenTicket]:
    return sorted(tickets, key=lambda ticket: _PRIORITY_RANK[ticket.priority])


def _health_label(account: AccountData, language: str) -> str:
    has_urgent = any(ticket.priority in ("critical", "high") for ticket in account.open_tickets)
    pct = account.utilization_pct
    if language == "en":
        if has_urgent or pct < 50:
            return "cautious"
        if pct < 75:
            return "stable with room to grow"
        return "healthy"
    if has_urgent or pct < 50:
        return "en atención"
    if pct < 75:
        return "estable con margen de adopción"
    return "saludable"


def _build_spanish_script(account: AccountData, today: date) -> str:
    account_name = _sanitize_text(account.account_name)
    renewal_text = _format_date(account.renewal_date, "es")
    days_to_renewal = (account.renewal_date - today).days
    health = _health_label(account, "es")
    utilization = round(account.utilization_pct)
    modules_text = _format_list([_sanitize_text(m) for m in account.modules], "es")

    if days_to_renewal > 0:
        renewal_timing = f"en {days_to_renewal} días"
    elif days_to_renewal == 0:
        renewal_timing = "hoy mismo"
    else:
        renewal_timing = f"hace {abs(days_to_renewal)} días"

    opening = _ensure_period(
        f"Resumen ejecutivo para la revisión con {_ensure_period(account_name)} "
        f"Estado: {health}, renovación el {renewal_text}, {renewal_timing}"
    )

    if account.active_users > account.purchased_users:
        adoption = (
            f"Hay {account.active_users} usuarios activos sobre {account.purchased_users} "
            f"contratados, un {utilization} por ciento de uso, lo que indica sobreuso. "
            f"Operan con {modules_text}."
        )
    else:
        spare = account.purchased_users - account.active_users
        adoption = (
            f"Hay {account.active_users} usuarios activos de {account.purchased_users} "
            f"contratados, un {utilization} por ciento de adopción y {spare} asientos libres. "
            f"Operan con {modules_text}."
        )

    sorted_tickets = _sort_tickets(account.open_tickets)
    if not sorted_tickets:
        risks = "No hay tickets abiertos registrados."
    else:
        count = len(sorted_tickets)
        ticket_word = "ticket abierto" if count == 1 else "tickets abiertos"
        top_tickets = sorted_tickets[:2]
        details = [
            f"prioridad {_SPANISH_PRIORITY[t.priority]}: "
            f"{_lowercase_lead(_sanitize_text(t.summary).rstrip('.'))}"
            for t in top_tickets
        ]
        extra = ""
        if count > 2:
            remaining = count - 2
            extra = (
                f" Queda {remaining} adicional de menor prioridad."
                if remaining == 1
                else f" Quedan {remaining} adicionales de menor prioridad."
            )
        risks = (
            f"En riesgos, tienen {count} {ticket_word}. "
            f"Destacan {_format_list(details, 'es')}.{extra}"
        )

    suggestions = _pick_expansion_suggestions(account.modules, "es")
    notes = _ensure_period(_lowercase_lead(_sanitize_text(account.last_call_notes)))
    if suggestions:
        expansion = (
            f"Como expansión, conviene explorar {_format_list(suggestions, 'es')}. "
            f"En la última llamada se indicó que {notes}"
        )
    else:
        expansion = (
            f"Como expansión, conviene profundizar su suite actual. "
            f"En la última llamada se indicó que {notes}"
        )

    questions = (
        "Para abrir la reunión: "
        "¿qué bloqueos deben resolverse primero antes del cierre mensual? "
        "¿Cómo avanza la adopción en los equipos con asientos libres? "
        "¿Qué falta para confirmar la expansión al renovar?"
    )

    return _sanitize_text(" ".join([opening, adoption, risks, expansion, questions]))


def _build_english_script(account: AccountData, today: date) -> str:
    account_name = _sanitize_text(account.account_name)
    renewal_text = _format_date(account.renewal_date, "en")
    days_to_renewal = (account.renewal_date - today).days
    health = _health_label(account, "en")
    utilization = round(account.utilization_pct)
    modules_text = _format_list([_sanitize_text(m) for m in account.modules], "en")

    if days_to_renewal > 0:
        renewal_timing = f"in {days_to_renewal} days"
    elif days_to_renewal == 0:
        renewal_timing = "today"
    else:
        renewal_timing = f"{abs(days_to_renewal)} days ago"

    opening = _ensure_period(
        f"Executive briefing ahead of the review with {_ensure_period(account_name)} "
        f"Account health is {health}, with renewal on {renewal_text}, {renewal_timing}"
    )

    if account.active_users > account.purchased_users:
        adoption = (
            f"On license usage, there are {account.active_users} active users against "
            f"{account.purchased_users} purchased seats, reaching {utilization} percent "
            f"utilization and signaling overage that should be addressed at renewal. "
            f"Active modules include {modules_text}."
        )
    else:
        spare = account.purchased_users - account.active_users
        adoption = (
            f"On license usage, there are {account.active_users} active users out of "
            f"{account.purchased_users} purchased seats, or {utilization} percent adoption, "
            f"leaving {spare} seats available. "
            f"Active modules include {modules_text}."
        )

    sorted_tickets = _sort_tickets(account.open_tickets)
    if not sorted_tickets:
        risks = "On the risk side, there are no open support tickets right now."
    else:
        count = len(sorted_tickets)
        ticket_word = "open ticket" if count == 1 else "open tickets"
        top_tickets = sorted_tickets[:2]
        details = [
            f"a {t.priority} priority issue regarding "
            f"{_lowercase_lead(_sanitize_text(t.summary).rstrip('.'))}"
            for t in top_tickets
        ]
        extra = ""
        if count > 2:
            remaining = count - 2
            extra = (
                f" There is also {remaining} lower priority ticket in the queue."
                if remaining == 1
                else f" There are also {remaining} lower priority tickets in the queue."
            )
        risks = (
            f"The main risk area involves {count} {ticket_word}. "
            f"Top items are {_format_list(details, 'en')}.{extra}"
        )

    suggestions = _pick_expansion_suggestions(account.modules, "en")
    notes = _ensure_period(_sanitize_text(account.last_call_notes))
    if suggestions:
        expansion = (
            f"Based on the current module footprint, expansion opportunities include "
            f"{_format_list(suggestions, 'en')}. "
            f"From the last call notes: {notes}"
        )
    else:
        expansion = (
            f"For expansion, the focus should be deepening adoption across the existing suite "
            f"before adding capacity. From the last call notes: {notes}"
        )

    questions = (
        "To open the meeting, consider three questions. "
        "Which operational blockers need to be resolved first to protect your monthly close? "
        "Where do you see the biggest adoption gap among teams with unused seats? "
        "What outcomes would give you confidence to expand ahead of renewal?"
    )

    return _sanitize_text(" ".join([opening, adoption, risks, expansion, questions]))


def build_script(account: AccountData, *, today: date | None = None) -> str:
    """Build a natural 60 to 90 second plain-text executive briefing script."""
    reference_date = today or date.today()
    if account.language == "en":
        return _build_english_script(account, reference_date)
    return _build_spanish_script(account, reference_date)
