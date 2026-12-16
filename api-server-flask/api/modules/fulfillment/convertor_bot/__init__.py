# -*- encoding: utf-8 -*-
"""
convertor_bot — WhatsApp group bot for part-convertor sheets.

Posts photo orders from Submitted Orders into this deployment's WhatsApp group, and
applies the part-convertor .xlsx a team member replies with. The WhatsApp side is a
separate Node service (whatsapp-bridge/, Baileys) that talks only to the internal API
in router_internal.py; all logic and state live here.

Plan, decisions and edge cases: docs/WHATSAPP_PART_CONVERTOR_BOT.md
"""
