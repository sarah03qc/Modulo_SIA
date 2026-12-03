/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Carga, validación, error y recuperación de las páginas operativas.
 */
import { render, screen as pantalla, waitFor } from '@testing-library/react';
import eventoUsuario from '@testing-library/user-event';
import CasosPagina from '../src/funcionalidades/casos/CasosPagina';
import ListaReferencias from '../src/funcionalidades/referencias/ListaReferencias';
import PosiblesReferenciasPagina from '../src/funcionalidades/posibles/PosiblesReferenciasPagina';
import SesionesPagina from '../src/funcionalidades/sesiones/SesionesPagina';
import SelectorCasoActivo from '../src/funcionalidades/atenciones/SelectorCasoActivo';

const CONTEXTO = { puedeCrearReferencia: true };

function Pendiente() {
  return new Promise(() => {});
}

describe('posibles referencias', () => {
  test('muestra la carga y permite crear la referencia de una sugerencia', async () => {
    const usuario = eventoUsuario.setup();
    let resolver;
    const espera = new Promise((aceptar) => {
      resolver = aceptar;
    });
    const navegar = jest.fn();
    const solicitarApi = jest.fn(() => espera);
    render(
      <PosiblesReferenciasPagina
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={CONTEXTO}
        navegar={navegar}
        solicitarApi={solicitarApi}
      />
    );
    expect(pantalla.getByRole('status')).toHaveTextContent('Cargando posibles referencias.');
    resolver({
      modo: 'SINTETICO',
      total: 1,
      items: [{
        posibleId: 77,
        personId: 'SYN-1100102-80',
        nombre: 'Persona aislada',
        establecimiento: 'Establecimiento sintético',
        criterioEtiqueta: 'Criterio sintético de tamizaje. No es un diagnóstico.',
        sistemaOrigen: 'SIDINACC_LOCAL_SINTETICO',
        fechaDeteccion: '2026-11-18',
        estado: 'PENDIENTE',
        puedeCrearReferencia: true
      }]
    });
    await usuario.click(await pantalla.findByRole('button', { name: 'Crear referencia' }));
    expect(navegar).toHaveBeenCalledWith('referencia-nueva', {
      personId: 'SYN-1100102-80',
      posibleId: 77
    });
  });

  test('informa el fallo y recupera la lista vacía', async () => {
    const usuario = eventoUsuario.setup();
    let llamadas = 0;
    const solicitarApi = jest.fn(async () => {
      llamadas += 1;
      if (llamadas === 1) {
        throw new Error('No fue posible comunicarse con la API.');
      }
      return { modo: 'SINTETICO', total: 0, items: [] };
    });
    render(
      <PosiblesReferenciasPagina
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={CONTEXTO}
        navegar={jest.fn()}
        solicitarApi={solicitarApi}
      />
    );
    expect(
      await pantalla.findByText('No fue posible comunicarse con la API.')
    ).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Aplicar filtros' }));
    expect(
      await pantalla.findByText('No hay posibles referencias para este criterio.')
    ).toBeTruthy();
  });
});

describe('referencias', () => {
  test('muestra la carga, el error y la bandeja vacía al cambiar el filtro', async () => {
    const usuario = eventoUsuario.setup();
    let llamadas = 0;
    const solicitarApi = jest.fn(async () => {
      llamadas += 1;
      if (llamadas === 1) {
        throw new Error('La bandeja no está disponible.');
      }
      return { result: { items: [], total: 0, totalAmbito: 0 }, query: { pageSize: 20 } };
    });
    const { rerender } = render(
      <ListaReferencias
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={CONTEXTO}
        navegar={jest.fn()}
        solicitarApi={() => Pendiente()}
      />
    );
    expect(pantalla.getByRole('status')).toHaveTextContent('Cargando.');
    rerender(
      <ListaReferencias
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        contexto={CONTEXTO}
        navegar={jest.fn()}
        solicitarApi={solicitarApi}
      />
    );
    expect(await pantalla.findByText('La bandeja no está disponible.')).toBeTruthy();
    await usuario.type(pantalla.getByLabelText('Consecutivo'), 'REF-900');
    expect(
      await pantalla.findByText('No hay referencias para ese criterio.')
    ).toBeTruthy();
  });
});

describe('casos', () => {
  test('muestra la carga, el error y se recupera al filtrar', async () => {
    const usuario = eventoUsuario.setup();
    let llamadas = 0;
    const solicitarApi = jest.fn(async () => {
      llamadas += 1;
      if (llamadas === 1) {
        throw new Error('No fue posible comunicarse con la API.');
      }
      return { items: [], total: 0, page: 1, pageSize: 20 };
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
    expect(pantalla.getByRole('heading', { name: 'Lista de Atención Interdisciplinaria' }))
      .toBeTruthy();
    expect(
      await pantalla.findByText('No fue posible comunicarse con la API.')
    ).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Aplicar filtros' }));
    expect(
      await pantalla.findByText('No hay casos que coincidan con el criterio.')
    ).toBeTruthy();
  });
});

describe('sesiones', () => {
  test('conserva el lugar si el registro falla', async () => {
    const usuario = eventoUsuario.setup();
    const catalogo = { disciplinas: { disponibilidad: 'DISPONIBLE', items: [] } };
    const solicitarApi = jest.fn(async (_base, ruta, opciones = {}) => {
      if (ruta === '/api/proceso/catalogos') {
        return catalogo;
      }
      if (ruta === '/api/proceso/sesiones' && opciones.metodo === 'POST') {
        throw new Error('No fue posible comunicarse con la API.');
      }
      if (ruta === '/api/proceso/sesiones') {
        return { items: [] };
      }
      throw new Error(`Ruta no prevista: ${ruta}`);
    });
    render(
      <SesionesPagina
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        parametros={{}}
        solicitarApi={solicitarApi}
      />
    );
    expect(pantalla.getByRole('status')).toHaveTextContent('Cargando sesiones.');
    expect(
      await pantalla.findByText('No hay sesiones en esta Oficina Local.')
    ).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Nueva sesión' }));
    await usuario.type(pantalla.getByLabelText('Fecha'), '2026-11-18');
    await usuario.type(pantalla.getByLabelText('Hora de inicio'), '08:00');
    await usuario.type(pantalla.getByLabelText('Hora de finalización'), '09:00');
    await usuario.type(pantalla.getByLabelText('Lugar'), 'Sala sintética');
    await usuario.click(pantalla.getByRole('button', { name: 'Guardar sesión' }));
    expect(
      await pantalla.findByText('No fue posible comunicarse con la API.')
    ).toBeTruthy();
    expect(pantalla.getByLabelText('Lugar')).toHaveValue('Sala sintética');
  });
});

describe('selección de caso activo', () => {
  test('valida el criterio, muestra el error y permite elegir al reintentar', async () => {
    const usuario = eventoUsuario.setup();
    const elegido = jest.fn();
    let llamadas = 0;
    const solicitarApi = jest.fn(async () => {
      llamadas += 1;
      if (llamadas === 1) {
        throw new Error('La consulta de casos no está disponible.');
      }
      return {
        items: [{
          casoId: 40,
          estado: 'ACTIVO',
          nombre: 'Persona aislada',
          identificacion: 'SYN-1100102-80'
        }]
      };
    });
    render(
      <SelectorCasoActivo
        titulo="Elegir caso activo"
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        solicitarApi={solicitarApi}
        alSeleccionar={elegido}
        alCerrar={jest.fn()}
      />
    );
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar' }));
    expect(pantalla.getByText('Escriba el nombre o parte del nombre.')).toBeTruthy();
    await usuario.type(pantalla.getByLabelText('Nombre de la persona'), 'Aislada');
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar' }));
    expect(await pantalla.findByText('La consulta de casos no está disponible.')).toBeTruthy();
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar' }));
    await usuario.click(await pantalla.findByRole('button', { name: /Seleccionar/ }));
    await waitFor(() => {
      expect(elegido).toHaveBeenCalledWith(expect.objectContaining({ casoId: 40 }));
    });
  });

  test('una búsqueda sin casos activos explica el criterio', async () => {
    const usuario = eventoUsuario.setup();
    const solicitarApi = jest.fn(async () => ({
      items: [{ casoId: 8, estado: 'CERRADO', identificacion: 'SYN-8', nombre: 'Cerrada' }]
    }));
    render(
      <SelectorCasoActivo
        titulo="Elegir caso activo"
        direccionApi="http://127.0.0.1:4000"
        identidad="dev-oficina-hatillo"
        solicitarApi={solicitarApi}
        alSeleccionar={jest.fn()}
        alCerrar={jest.fn()}
      />
    );
    await usuario.type(pantalla.getByLabelText('Nombre de la persona'), 'Cerrada');
    await usuario.click(pantalla.getByRole('button', { name: 'Buscar' }));
    expect(await pantalla.findByText(
      'No se encontraron personas con un caso activo de '
      + 'Atención Interdisciplinaria que coincidan con los criterios de búsqueda'
    )).toBeTruthy();
    expect(solicitarApi.mock.calls[0][1]).toContain('estado=ACTIVO');
    expect(pantalla.queryByRole('button', { name: /Seleccionar/ })).toBeNull();
  });
});
