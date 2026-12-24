import { AxiosError, AxiosHeaders } from "axios";
import { describe, expect, it } from "vitest";
import { validateFile } from "../pages/Upload";
import { errorMessage } from "../services/api";
import { formatBytes, pct } from "../utils/format";

const file = (name: string, size = 10) => new File([new Uint8Array(size)], name);

describe("validateFile", () => {
  it("accepts supported types", () => {
    for (const n of ["a.pdf", "b.DOCX", "c.txt", "d.png", "e.jpg", "f.jpeg"]) expect(validateFile(file(n))).toBeNull();
  });
  it("rejects unsupported types", () => expect(validateFile(file("malware.exe"))).toMatch(/Unsupported type/));
  it("rejects empty files", () => expect(validateFile(file("a.pdf", 0))).toMatch(/empty/));
  it("rejects files over the size limit", () => {
    const big = new File(["x"], "big.pdf");
    Object.defineProperty(big, "size", { value: 26 * 1024 * 1024 });
    expect(validateFile(big)).toMatch(/limit/);
  });
});

function axiosErr(status: number | null, data?: unknown) {
  const err = new AxiosError("fail", status ? "ERR_BAD_RESPONSE" : "ERR_NETWORK", undefined, {}, status ? ({ status, data, statusText: "", headers: {}, config: { headers: new AxiosHeaders() } } as any) : undefined);
  return err;
}

describe("errorMessage", () => {
  it("uses the server's detail string", () => expect(errorMessage(axiosErr(400, { detail: "Bad file" }))).toBe("Bad file"));
  it("explains network failures without leaking internals", () => expect(errorMessage(axiosErr(null))).toMatch(/Cannot reach the server/));
  it("hides 500 details", () => expect(errorMessage(axiosErr(500, { detail: undefined }))).toMatch(/server hit an error/));
  it("handles rate limits", () => expect(errorMessage(axiosErr(429, {}))).toMatch(/Too many/));
  it("falls back for unknown errors", () => expect(errorMessage(new Error("boom"), "fallback")).toBe("fallback"));
});

describe("format", () => {
  it("formats bytes", () => { expect(formatBytes(0)).toMatch(/0/); expect(formatBytes(2048)).toMatch(/KB/); });
  it("formats percentages", () => expect(pct(0.456)).toBe("46%"));
});
