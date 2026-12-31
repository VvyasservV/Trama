import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Inicio from "./Inicio";
import { CONFIG as config } from "./pruebas";

// El chat de ejemplo espera a estar en pantalla y se desplaza solo; jsdom no hace ninguna de las dos
beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  Element.prototype.scrollTo = () => {};
});

test("la portada invita al negocio a registrarse y deja la demostración en segundo lugar", () => {
  const { container } = render(<Inicio config={config} />);
  const principales = container.querySelectorAll(".hero-acciones .boton-principal");
  expect([...principales].map((b) => b.textContent)).toEqual(["Registrar mi negocio"]);
  expect(principales[0].getAttribute("href")).toBe("#/negocio/registro");
  for (const enlace of screen.getAllByRole("link", { name: "Ver demostración" })) {
    expect(enlace.getAttribute("href")).toBe("#/demostracion");
    expect(enlace.className).toBe("boton-secundario");
  }
  expect(screen.queryByText(/como cliente/)).toBeNull();
});

test("quien viene a pagar sabe que debe abrir el enlace de su negocio", () => {
  render(<Inicio config={config} />);
  screen.getByText("¿Vienes a pagar? Abre el enlace que te mandó el negocio.");
});

test("la demostración no pide código", () => {
  render(<Inicio config={config} />);
  expect(screen.queryByRole("textbox")).toBeNull();
});

test("el chat de ejemplo se puede recorrer con el teclado", () => {
  render(<Inicio config={config} />);
  expect(screen.getByRole("log", { name: "Conversación de ejemplo" }).tabIndex).toBe(0);
});
