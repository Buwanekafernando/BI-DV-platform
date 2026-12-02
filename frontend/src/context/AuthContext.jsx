import { useState, useEffect } from "react";
import api from "../services/api";
import { AuthContext } from "./authContextValue";

export const AuthProvider = ({ children }) => {
    const [user, setUser] = useState(null);
    const [loading, setLoading] = useState(() => Boolean(localStorage.getItem("token")));

    useEffect(() => {
        if (!localStorage.getItem("token")) return undefined;

        let active = true;
        api.get("/auth/me")
            .then((response) => {
                if (active) setUser(response.data);
            })
            .catch(() => {
                if (active) {
                    localStorage.removeItem("token");
                    setUser(null);
                }
            })
            .finally(() => {
                if (active) setLoading(false);
            });

        return () => { active = false; };
    }, []);

    const login = async (email, password) => {
        const response = await api.post("/auth/login", { email, password });
        const { access_token } = response.data;

        localStorage.setItem("token", access_token);

        // Fetch user details immediately
        const userRes = await api.get("/auth/me");
        setUser(userRes.data);
        return true;
    };

    const register = async (email, username, password) => {
        await api.post("/auth/register", { email, username, password });
        return login(email, password); // Auto login after register
    };

    const logout = () => {
        localStorage.removeItem("token");
        setUser(null);
    };

    return (
        <AuthContext.Provider value={{ user, login, register, logout, loading }}>
            {children}
        </AuthContext.Provider>
    );
};
