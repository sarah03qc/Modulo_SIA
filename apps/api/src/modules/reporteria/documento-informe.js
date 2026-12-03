/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-16.
 * Modificación: 2026-11-27. El informe se descarga en PDF.
 * HU-050. No es la consolidación tabular ni el reporte individual de un caso.
 */
'use strict';

const { TEXTO_COBERTURA } = require('./definiciones-analiticas');
const { CrearPdfPresentacion } = require('../../common/pdf-presentacion');

function Imagenes(opciones) {
  const mapa = new Map();
  for (const grafico of opciones.graficos || []) {
    mapa.set(grafico.numero, grafico.png);
  }
  return mapa;
}

/**
 * Arma el PDF del informe con los gráficos ya renderizados en la aplicación.
 *
 * @param {object} modelo Identificación, corte y análisis.
 * @param {object} opciones Persistencia y gráficos PNG.
 * @returns {Buffer} Documento PDF.
 */
function CrearDocumentoInforme(modelo, opciones = {}) {
  const imagenes = Imagenes(opciones);
  const nota = opciones.persistido
    ? []
    : ['El informe no quedó registrado para consultarlo después.'];
  const secciones = [
    {
      titulo: 'Corte',
      parrafos: [
        `Personas únicas atendidas: ${
          modelo.personasUnicas == null ? 'No registrado' : modelo.personasUnicas
        }. `
          + `Total de atenciones: ${
            modelo.totalAtenciones == null ? 'No registrado' : modelo.totalAtenciones
          }. `
          + 'Una persona con varias atenciones cuenta una vez en personas únicas. '
          + 'Una grupal con varias personas sigue siendo una actividad.',
        TEXTO_COBERTURA,
        ...nota
      ]
    },
    ...modelo.visualizaciones.map((item) => {
      const etiquetas = (item.serie || [])
        .filter((fila) => !String(fila.etiqueta || '').startsWith('[meta] '))
        .map((fila) => `${fila.etiqueta}: ${fila.cantidad}`);
      const nota = item.nota || '';
      const fecha = nota.includes(item.fechaAplicada || '—')
        ? ''
        : (item.fechaAplicada || '');
      const mensaje = item.mensaje && item.mensaje !== nota && item.mensaje !== fecha
        ? item.mensaje
        : '';
      const parrafos = [
        fecha,
        `Filtros: ${item.filtrosTexto || 'Ninguno adicional.'}`,
        nota,
        mensaje,
        item.porcentaje != null
          ? `${item.porcentaje} % (${item.numerador} de ${item.denominador})`
          : '',
        item.formato === 'KPI_CANTIDAD' && item.numerador != null
          ? `${item.numerador} personas`
          : '',
        imagenes.has(item.numero) ? '' : etiquetas.join('. '),
        'Análisis',
        item.analisis || ''
      ].filter(Boolean);
      return {
        titulo: `${item.numero}. ${item.titulo}`,
        imagen: imagenes.get(item.numero) || null,
        parrafos
      };
    })
  ];
  return CrearPdfPresentacion({
    titulo: modelo.titulo,
    ambito: modelo.unidad || modelo.ambito,
    metadatos: [
      { etiqueta: 'Responsable', valor: modelo.responsable },
      { etiqueta: 'Rol', valor: modelo.rol },
      { etiqueta: 'Ámbito', valor: modelo.ambito },
      { etiqueta: 'Oficina local', valor: modelo.oficinaLocalId },
      { etiqueta: 'Región', valor: modelo.regionId },
      { etiqueta: 'Fecha y hora', valor: modelo.fechaHoraLocal },
      { etiqueta: 'Fecha del corte', valor: modelo.fechaCalendario },
      { etiqueta: 'Zona horaria', valor: modelo.zonaHoraria },
      { etiqueta: 'Período', valor: modelo.anio },
      { etiqueta: 'Filtros', valor: modelo.filtrosVisibles || modelo.filtrosResumen }
    ],
    secciones
  });
}

module.exports = { CrearDocumentoInforme };
