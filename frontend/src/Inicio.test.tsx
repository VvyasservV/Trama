import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import Inicio from "./Inicio";
import { CONFIG as config } from "./pruebas";

// El chat de ejemplo espera a estar en pantalla y se desplaza solo; jsdom no hace ninguna de las dos
beforeEach(() => {
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  Element.prototype.scrollTo = () => {};
});

test("la portada invita al negocio a registrarse y deja la demostración en segundo lugar", () => {
  const { container } = render(<Inicio config={{ ...config, demo: true }} />);
  const principales = container.querySelectorAll(".hero-acciones .boton-principal");
  expect([...principales].map((b) => b.textContent)).toEqual(["Registrar mi negocio"]);
  expect(principales[0].getAttribute("href")).toBe("#/negocio/registro");
  expect(screen.getByRole("button", { name: "Ver demostración" }).className).toBe("boton-secundario");
  expect(screen.queryByText(/como cliente/)).toBeNull();
});

test("quien viene a pagar sabe que debe abrir el enlace de su negocio", () => {
  for (const demo of [true, false]) {
    const { unmount } = render(<Inicio config={{ ...config, demo }} />);
    expect(screen.getByText("¿Vienes a pagar? Abre el enlace que te mandó el negocio.")).toBeTruthy();
    unmount();
  }
});

test("ver demostración lleva al formulario del pedido de muestra", () => {
  const bajar = vi.fn();
  Element.prototype.scrollIntoView = bajar;
  render(<Inicio config={{ ...config, demo: true }} />);
  fireEvent.click(screen.getByRole("button", { name: "Ver demostración" }));
  expect(bajar).toHaveBeenCalled();
  expect(document.activeElement).toBe(screen.getByLabelText("Código de prueba"));
  expect(screen.getByRole("heading", { name: "Demostración" })).toBeTruthy();
});

test("sin demostración activa no se ofrece", () => {
  render(<Inicio config={{ ...config, demo: false }} />);
  expect(screen.queryByRole("button", { name: "Ver demostración" })).toBeNull();
});
