# -*- encoding: utf-8 -*-
"""
Dealer Business Logic for MySQL
"""

import re
from datetime import datetime
from api.models import Dealer, mysql_manager
from api.core.logging import get_logger

logger = get_logger(__name__)

# Cache to avoid repeated database lookups
_dealer_cache = {}


_GSTIN = re.compile(r'^[0-9]{2}[A-Z0-9]{13}$')


def normalize_gstin(value):
    """A GSTIN as stored (15 characters, upper case), or None when `value` is not one."""
    g = re.sub(r'\s+', '', str(value or '')).upper()
    return g if _GSTIN.match(g) else None


def _by_gstin(gstin):
    rows = mysql_manager.execute_query(
        'SELECT dealer_id FROM dealer WHERE gstin = %s ORDER BY dealer_id LIMIT 1', (gstin,)) or []
    return rows[0]['dealer_id'] if rows else None


def _set_gstin(dealer_id, gstin):
    mysql_manager.execute_query(
        "UPDATE dealer SET gstin = %s, updated_at = %s WHERE dealer_id = %s AND (gstin IS NULL OR gstin = '')",
        (gstin, datetime.utcnow(), dealer_id), fetch=False)


def get_or_create_dealer(dealer_name, dealer_code=None, gstin=None):
    """
    Get an existing dealer or create a new one.

    Lookup order:
      1. If a GSTIN is given: the dealer with that GSTIN. Bizom's invoices cut the party
         name short, at different lengths, so a name alone made two dealers of one shop.
      2. If dealer_code provided: find by dealer_code
      3. Fall back to find by name — not a dealer that has a different GSTIN
      4. Create new dealer if not found (with the GSTIN)
    A dealer found by code or name that has no GSTIN yet is given this one.

    Args:
        dealer_name: Name of the dealer
        dealer_code: Optional dealer code
        gstin: Optional GSTIN (the order's Purchaser SAP Code on Ebco)

    Returns:
        int: Dealer ID
    """
    dealer_name = dealer_name.strip() if dealer_name else ''
    dealer_code = dealer_code.strip() if dealer_code else None
    gstin = normalize_gstin(gstin)

    if not dealer_name and not dealer_code:
        raise ValueError("Dealer name or code must be provided")

    if gstin:
        gkey = f'gst:{gstin}'
        if gkey in _dealer_cache:
            return _dealer_cache[gkey]
        found = _by_gstin(gstin)
        if found:
            _dealer_cache[gkey] = found
            return found

    logger.debug("get_or_create_dealer", extra={'dealer_name': dealer_name, 'dealer_code': dealer_code})

    # Check cache by code first, then by name. With a GSTIN that no dealer has yet, the
    # cache is skipped: a name cached for another GSTIN is another shop.
    cache_key = dealer_code if dealer_code else dealer_name.lower()
    if not gstin and cache_key in _dealer_cache:
        logger.debug("Dealer cache hit", extra={'dealer_id': _dealer_cache[cache_key]})
        return _dealer_cache[cache_key]

    # 1. Try lookup by dealer_code
    if dealer_code:
        try:
            dealer = Dealer.find_by_code(dealer_code)
            if dealer:
                logger.debug("Found dealer by code", extra={'dealer_id': dealer.dealer_id})
                if gstin:
                    _set_gstin(dealer.dealer_id, gstin)
                _dealer_cache[cache_key] = dealer.dealer_id
                if dealer_name and dealer_name.lower():
                    _dealer_cache[dealer_name.lower()] = dealer.dealer_id
                return dealer.dealer_id
        except Exception as e:
            logger.warning("Error querying dealer by code", extra={'dealer_code': dealer_code, 'error': str(e)})

    # 2. Try lookup by name
    if dealer_name:
        try:
            dealer = Dealer.find_by_name(dealer_name)
            other = normalize_gstin(getattr(dealer, 'gstin', None)) if dealer else None
            if dealer and gstin and other and other != gstin:
                dealer = None          # same name, another GSTIN: another shop
            if dealer:
                if gstin:
                    _set_gstin(dealer.dealer_id, gstin)
                logger.debug("Found dealer by name", extra={'dealer_id': dealer.dealer_id})
                # Update dealer_code if we now have it and it wasn't set
                if dealer_code and not dealer.dealer_code:
                    dealer.dealer_code = dealer_code
                    dealer.save()
                    logger.debug("Updated dealer code", extra={'dealer_code': dealer_code})
                _dealer_cache[cache_key] = dealer.dealer_id
                return dealer.dealer_id
        except Exception as e:
            logger.warning("Error querying dealer by name", extra={'dealer_name': dealer_name, 'error': str(e)})

    # 3. Create new dealer
    try:
        dealer = Dealer(
            name=dealer_name or dealer_code,
            dealer_code=dealer_code,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        dealer.save()

        dealer_id = dealer.dealer_id
        if gstin:
            _set_gstin(dealer_id, gstin)
            _dealer_cache[f'gst:{gstin}'] = dealer_id
        logger.debug("Created new dealer", extra={'dealer_id': dealer_id, 'dealer_name': dealer_name})

        _dealer_cache[cache_key] = dealer_id
        if dealer_name and dealer_name.lower() != cache_key:
            _dealer_cache[dealer_name.lower()] = dealer_id
        return dealer_id

    except Exception as e:
        logger.exception("Error creating dealer", extra={'dealer_name': dealer_name})
        raise e


def clear_dealer_cache():
    """Clear the dealer cache — useful for testing."""
    global _dealer_cache
    _dealer_cache = {}
    logger.debug("Dealer cache cleared")
