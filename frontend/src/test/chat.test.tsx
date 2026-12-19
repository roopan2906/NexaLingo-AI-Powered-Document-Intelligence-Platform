import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Chat from "../pages/Chat";
import { api } from "../services/api";
import type { ChatMessage } from "../types";
import { renderApp } from "./helpers";

const msg = (o: Partial<ChatMessage>): ChatMessage => ({ id: 1, role: "assistant", content: "", sources: [], grounded: true, engine: "extractive", created_at: "2026-01-01T00:00:00Z", ...o });

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  vi.spyOn(api, "listDocuments").mockResolvedValue({ items: [{ id: 7, filename: "report.pdf", file_type: "pdf", status: "processed" } as any], total: 1, page: 1, page_size: 100 } as any);
  vi.spyOn(api, "chatSessions").mockResolvedValue([]);
  vi.spyOn(api, "suggestions").mockResolvedValue({ questions: ["What is the objective?"] } as any);
});

async function ask(q: string) {
  renderApp(<Chat />, "/chat?doc=7");
  const input = await screen.findByLabelText("Your question");
  await waitFor(() => expect(input).toBeEnabled());
  fireEvent.change(input, { target: { value: q } });
  fireEvent.click(screen.getByRole("button", { name: /send question/i }));
}

describe("Chat", () => {
  it("shows the answer with source page numbers", async () => {
    vi.spyOn(api, "ask").mockResolvedValue({
      session_id: 1,
      user_message: msg({ id: 10, role: "user", content: "Budget?", grounded: null }),
      assistant_message: msg({ id: 11, content: "The budget is $250,000.", sources: [{ document_id: 7, document_name: "report.pdf", page: 3, section: "Intro", excerpt: "a budget of $250,000", score: 0.8 }] }),
    });
    await ask("Budget?");
    expect(await screen.findByText("The budget is $250,000.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /1 source/i }));
    expect(screen.getByText("Page 3")).toBeInTheDocument();
    expect(screen.getByText(/a budget of \$250,000/)).toBeInTheDocument();
  });

  it("renders a not-found answer with no sources", async () => {
    vi.spyOn(api, "ask").mockResolvedValue({
      session_id: 1,
      user_message: msg({ id: 10, role: "user", content: "Weather?", grounded: null }),
      assistant_message: msg({ id: 11, content: "I could not find that information in the selected document(s).", grounded: false }),
    });
    await ask("Weather?");
    expect(await screen.findByText(/could not find that information/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /source/i })).not.toBeInTheDocument();
  });

  it("shows an error and restores the question when the request fails", async () => {
    vi.spyOn(api, "ask").mockRejectedValue(Object.assign(new Error("x"), { isAxiosError: true, response: { status: 409, data: { detail: "Document is still processing." } } }));
    await ask("Anything?");
    expect(await screen.findByText(/still processing/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Your question")).toHaveValue("Anything?");
  });
});
