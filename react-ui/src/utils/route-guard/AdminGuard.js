import React from 'react';
import { useSelector } from 'react-redux';
import { Redirect } from 'react-router-dom';

// `alsoRoles`: other roles this one page lets in besides admin (see EXTRA_ROLES_FOR_PATH in
// utils/roleScope.js); the page's API must allow the same roles.
const AdminGuard = ({ children, alsoRoles = [] }) => {
    const { user, isLoggedIn } = useSelector((state) => state.account);

    if (!isLoggedIn) return <Redirect to="/login" />;
    if (!user || (user.role !== 'admin' && !alsoRoles.includes(user.role))) return <Redirect to="/home" />;

    return children;
};

export default AdminGuard;
