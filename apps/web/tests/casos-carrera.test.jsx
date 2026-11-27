/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Una respuesta tardía no reemplaza el filtro que el usuario ya aplicó.
 */
import { render, screen as pantalla } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import CasosPagina from '../src/funcionalidades/casos/CasosPagina';

function Pagina(identificacion) {
  return {
    items: [{
      casoId: identificacion === 'SYN-1100102-08' ? 8 : 1,
      identificacion,
      nombre: identificacion === 'SYN-1100102-08' ? 'Persona reciente' : 'Persona antigua',
      establecimientoId: 1100102,
      estado: 'ACTIVO',
      prioridadCodigo: 'BAJO',
      prioridadEtiqueta: 'Bajo',
      fechaApertura: '2026-11-26',
      fechaCierre: null
    }],
    total: 1,
    totalAmbito: 1,
    page: 1,
    pageSize: 20
  };
}

describe('carrera de consultas de casos', () => {
  test('la respuesta vieja no pisa el resultado del filtro nuevo', async () => {
    const usuario = eventoUsuario.setup();
    let resolverAntigua;
    const antigua = new Promise((resolver) => {
      resolverAntigua = resolver;
    });
    let llamadas = 0;
    const solicitarApi = jest.fn((base, ruta) => {
      llamadas += 1;
      if (llamadas === 1) {
        return antigua;
      }
      expect(ruta).toContain('identificacion=SYN-1100102-08');
      return Promise.resolve(Pagina('SYN-1100102-08'));
    });
    render(
      <CasosPagina
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={{ puedeVerDetalleCaso: false }}
        navegar={jest.fn()}
        solicitarApi={solicitarApi}
      />
    );
    await usuario.type(pantalla.getByLabelText('Identificación'), 'SYN-1100102-08');
    await usuario.click(pantalla.getByRole('button', { name: 'Aplicar filtros' }));
    expect(await pantalla.findByText('Persona reciente')).toBeTruthy();

    resolverAntigua(Pagina('SYN-1100102-01'));
    await Promise.resolve();
    expect(pantalla.getByText('Persona reciente')).toBeTruthy();
    expect(pantalla.queryByText('Persona antigua')).toBeNull();
  });
});
