/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-12-03.
 * HU-001 y HU-015. El corte abierto desde Inicio conserva su filtro.
 */
import { render, screen as pantalla, waitFor } from '@testing-library/react';
import ListaReferencias from '../src/funcionalidades/referencias/ListaReferencias';

const CONTEXTO = { puedeCrearReferencia: false, puedeConsultarReferencias: true };

function PaginaVacia() {
  return { result: { items: [], total: 0, totalAmbito: 0 }, query: { pageSize: 20 } };
}

function Renderizar(parametros, soloPendientes = false) {
  const solicitarApi = jest.fn(async () => PaginaVacia());
  render(
    <ListaReferencias
      direccionApi="http://127.0.0.1:4000"
      identidad="dev-establecimiento-unico"
      contexto={CONTEXTO}
      navegar={jest.fn()}
      parametros={parametros}
      soloPendientes={soloPendientes}
      solicitarApi={solicitarApi}
    />
  );
  return solicitarApi;
}

describe('bandeja de referencias', () => {
  test('el menú abre pendientes y el indicador con resultado no las sustituye', async () => {
    const pendientes = Renderizar({});
    await waitFor(() => expect(pendientes).toHaveBeenCalled());
    expect(pendientes.mock.calls[0][1]).toContain('status=PENDIENTE_REVISION');
    expect(pantalla.getByRole('tab', { name: 'Pendientes' })).toHaveAttribute(
      'aria-selected',
      'true'
    );

    const resultados = Renderizar({ estado: 'CON_RESULTADO' });
    await waitFor(() => expect(resultados).toHaveBeenCalled());
    expect(resultados.mock.calls[0][1]).toContain('statusGroup=CON_RESULTADO');
    expect(resultados.mock.calls[0][1]).not.toContain('status=');
    expect(pantalla.getAllByRole('tab', { name: 'Todas' })[1]).toHaveAttribute(
      'aria-selected',
      'true'
    );
  });

  test('todas las referencias no quedan marcadas como pendientes', async () => {
    const solicitarApi = Renderizar({ estado: '' });
    await waitFor(() => expect(solicitarApi).toHaveBeenCalled());
    expect(solicitarApi.mock.calls[0][1]).not.toContain('status=');
    expect(pantalla.getByRole('tab', { name: 'Todas' })).toHaveAttribute('aria-selected', 'true');
    expect(pantalla.getByLabelText('Estado')).toHaveValue('');
  });
});
