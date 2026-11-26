'use strict';

/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-26.
 * Un corte de conexión queda registrado y no pide cerrar el proceso.
 * Una excepción de otro tipo pide el cierre.
 */

const { EventEmitter } = require('events');
const { RegistrarProteccionDeProceso } = require('../src/common/proteccion-proceso');

describe('protección del proceso', () => {
  test('un corte de conexión se anota y no pide cerrar el proceso', () => {
    const destino = new EventEmitter();
    const registro = { error: jest.fn() };
    const salir = jest.fn();
    const retirar = RegistrarProteccionDeProceso(registro, destino, { salir });
    const fallo = new Error('password=secreto SELECT persona');
    fallo.code = 'ECONNRESET';

    destino.emit('unhandledRejection', fallo);
    destino.emit('uncaughtException', fallo);

    expect(registro.error).toHaveBeenNthCalledWith(1, 'Rechazo no controlado', {
      driverCode: 'ECONNRESET'
    });
    expect(registro.error).toHaveBeenNthCalledWith(2, 'Fallo de conexión recuperable', {
      driverCode: 'ECONNRESET'
    });
    expect(salir).not.toHaveBeenCalled();
    const texto = JSON.stringify(registro.error.mock.calls);
    expect(texto).not.toContain('secreto');
    expect(texto).not.toContain('persona');
    retirar();
    destino.emit('unhandledRejection', fallo);
    expect(registro.error).toHaveBeenCalledTimes(2);
  });

  test('una excepción ajena a la conexión pide cerrar el proceso', () => {
    const destino = new EventEmitter();
    const registro = { error: jest.fn() };
    const salir = jest.fn();
    const retirar = RegistrarProteccionDeProceso(registro, destino, { salir });

    destino.emit('uncaughtException', new Error('estado interno'));

    expect(registro.error).toHaveBeenCalledWith('Excepción no controlada', {
      driverCode: 'UNCAUGHT_EXCEPTION'
    });
    expect(salir).toHaveBeenCalledWith(1);
    expect(JSON.stringify(registro.error.mock.calls)).not.toContain('estado interno');
    retirar();
  });
});
