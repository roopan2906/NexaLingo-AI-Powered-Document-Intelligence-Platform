import { fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ProtectedRoute from "../components/ProtectedRoute";
import AppLayout, { NAV } from "../layouts/AppLayout";
import { Login, Register } from "../pages/Auth";
import { api } from "../services/api";
import { renderApp } from "./helpers";

beforeEach(() => { localStorage.clear(); document.documentElement.classList.remove("dark"); vi.restoreAllMocks(); });

describe("AppLayout", () => {
  const ui = () => renderApp(<Routes><Route element={<AppLayout />}><Route path="*" element={<div>page</div>} /></Route></Routes>);
  it("lists all 11 sidebar items", () => {
    ui();
    expect(NAV).toHaveLength(11);
    const sidebar = screen.getByTestId("sidebar-desktop");
    for (const item of NAV) expect(sidebar.textContent).toContain(item.label);
    for (const label of ["Dashboard", "My Documents", "Upload Documents", "AI Summarizer", "Chat with Documents", "Smart Search", "Document Comparison", "Information Extraction", "Insights & Analytics", "Reports & Exports", "Settings"]) expect(sidebar.textContent).toContain(label);
  });
  it("toggles dark mode and persists the choice", () => {
    ui();
    fireEvent.click(screen.getByRole("button", { name: /switch to dark mode/i }));
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(localStorage.getItem("nexalingo.theme")).toBe("dark");
    fireEvent.click(screen.getByRole("button", { name: /switch to light mode/i }));
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});

describe("ProtectedRoute", () => {
  it("redirects anonymous users to /login", async () => {
    renderApp(<Routes><Route path="/login" element={<div>login page</div>} /><Route element={<ProtectedRoute />}><Route path="/" element={<div>secret</div>} /></Route></Routes>);
    expect(await screen.findByText("login page")).toBeInTheDocument();
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
  });
});

describe("Login", () => {
  it("disables submit until both fields are filled", () => {
    renderApp(<Login />);
    const btn = screen.getByRole("button", { name: /sign in/i });
    expect(btn).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "x" } });
    expect(btn).toBeEnabled();
  });
  it("shows the server's error on failed login", async () => {
    vi.spyOn(api, "login").mockRejectedValue(Object.assign(new Error("x"), { isAxiosError: true, response: { status: 401, data: { detail: "Invalid email or password." } } }));
    renderApp(<Login />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: /sign in/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/invalid email or password/i));
  });
});

describe("Register", () => {
  it("rejects weak passwords client-side without calling the API", async () => {
    const spy = vi.spyOn(api, "register");
    renderApp(<Register />);
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Ann" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "ann@x.co" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "short1" } });
    fireEvent.click(screen.getByRole("button", { name: /create account/i }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent(/at least 8 characters/i));
    expect(spy).not.toHaveBeenCalled();
  });
});
