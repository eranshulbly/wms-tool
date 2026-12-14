import React from 'react';
import { useSelector } from 'react-redux';
import { Redirect, useLocation } from 'react-router-dom';

import { scopeForRole, scopeAllowsPath } from '../roleScope';

/**
 * Guards the supply sheet route so only users whose role has the
 * supply_sheet boolean permission can access it. Admins bypass the check, and so does a
 * scoped role whose scope lists the page (the Ebco ops manager: utils/roleScope.js).
 */
const SupplySheetGuard = ({ children }) => {
    const { user, isLoggedIn } = useSelector((state) => state.account);
    const { pathname } = useLocation();

    if (!isLoggedIn) return <Redirect to="/login" />;

    const scoped = scopeAllowsPath(scopeForRole(user?.role), pathname);
    if (user?.role !== 'admin' && !user?.permissions?.supply_sheet && !scoped) {
        return <Redirect to="/home" />;
    }

    return children;
};

export default SupplySheetGuard;
