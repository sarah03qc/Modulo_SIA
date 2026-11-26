'use strict';

const { EventEmitter } = require('events');
const { CargarConfiguracion } = require('../src/config/load-config');
const { CrearPasarelaBases, CrearClienteSql, ConvertirConfiguracionMssql } = require('../src/infrastructure/database/sql-client');
const { AfirmarLecturaInstitucional } = require('../src/infrastructure/database/institutional-read');
const { EntornoValido } = require('./env-fixture');

describe('clientes SQL', () => {
  test('prepara dos configuraciones con base y aplicación distintas', () => {
    const config = CargarConfiguracion(EntornoValido());
    const timeouts = {
      connectionTimeoutMs: config.connectionTimeoutMs,
      requestTimeoutMs: config.requestTimeoutMs
    };
    const sia = ConvertirConfiguracionMssql({ ...config.sia, appName: 'sia-cencinai-api' }, timeouts, config.poolMax);
    const sidinacc = ConvertirConfiguracionMssql(
      { ...config.sidinacc, appName: 'sia-cencinai-sidinacc-adapter' },
      timeouts,
      config.poolMax
    );

    expect(sia.database).toBe('SIA_CENCINAI');
    expect(sidinacc.database).toBe('SIDINACC_LOCAL');
    expect(sia.options.appName).not.toBe(sidinacc.options.appName);
    expect(sia).not.toBe(sidinacc);
  });

  test('el cliente institucional rechaza escritura y SELECT * sin abrir conexión', async () => {
    const config = CargarConfiguracion(EntornoValido());
    const ConectarGrupo = jest.fn();
    const gateway = CrearPasarelaBases(config, { ConectarGrupo });

    await expect(gateway.sidinacc.query('UPDATE dbo.ejemplo SET valor = 1')).rejects.toMatchObject({
      code: 'INFRASTRUCTURE_UNAVAILABLE'
    });
    await expect(gateway.sidinacc.query('SELECT * FROM dbo.ejemplo')).rejects.toMatchObject({
      code: 'INFRASTRUCTURE_UNAVAILABLE'
    });
    const blocked = [
      'SELECT 1 AS probe CREATE TABLE dbo.ejemplo (id int)',
      'SELECT 1 AS probe USE master',
      'SELECT 1 AS probe DENY SELECT ON SCHEMA::dbo TO public',
      'SELECT 1 AS probe DBCC CHECKDB',
      'SELECT 1 AS probe SELECT 2 AS other',
      'SELECT alias.* FROM dbo.ejemplo AS alias'
    ];
    for (const sqlText of blocked) {
      expect(() => AfirmarLecturaInstitucional(sqlText)).toThrow();
    }
    expect(() => AfirmarLecturaInstitucional('WITH cte AS (SELECT 1 AS n) SELECT n FROM cte')).not.toThrow();
    expect(ConectarGrupo).not.toHaveBeenCalled();
    expect(gateway.sia.writeFilterEnabled).toBe(false);
    expect(gateway.sidinacc.writeFilterEnabled).toBe(true);
    expect(() => AfirmarLecturaInstitucional("SELECT COUNT(*) AS total FROM sys.tables WHERE name = 'ejemplo'")).not.toThrow();
  });

  test('la transacción institucional rechaza una escritura antes de enviarla al motor', async () => {
    const config = CargarConfiguracion(EntornoValido());
    const rollback = jest.fn(async () => {});
    const client = CrearClienteSql({
      role: 'sidinacc',
      databaseName: config.sidinacc.database,
      writeFilterEnabled: true,
      mssqlConfig: {},
      ConectarGrupo: async () => ({ close: async () => {} }),
      beginTransaction: () => ({
        begin: async () => {},
        commit: async () => {},
        rollback
      })
    });
    await expect(client.EnTransaccion(async (transaction) => {
      await transaction.query('INSERT INTO dbo.ejemplo (valor) VALUES (1)');
    })).rejects.toMatchObject({ code: 'INFRASTRUCTURE_UNAVAILABLE' });
    expect(rollback).toHaveBeenCalledTimes(1);
  });

  test('un fallo de conexión no copia el mensaje del controlador a la respuesta de dominio', async () => {
    const config = CargarConfiguracion(EntornoValido());
    const gateway = CrearPasarelaBases(config, {
      ConectarGrupo: async () => {
        const error = new Error('Login failed for user sa password=sia-secret-value');
        error.code = 'ELOGIN';
        throw error;
      }
    });

    await expect(gateway.sia.query('SELECT 1 AS probe')).rejects.toMatchObject({
      code: 'INFRASTRUCTURE_UNAVAILABLE',
      message: 'La dependencia de base de datos no está disponible.',
      driverCode: 'ELOGIN'
    });
  });

  test('un error del conjunto de conexiones no tumba el proceso y se descarta', async () => {
    const config = CargarConfiguracion(EntornoValido());
    const grupos = [];
    const gateway = CrearPasarelaBases(config, {
      ConectarGrupo: async () => {
        const grupo = new EventEmitter();
        grupo.close = jest.fn(async () => {});
        grupo.request = () => ({
          input() {},
          query: async () => ({ recordset: [{ valor: 1 }] })
        });
        grupos.push(grupo);
        return grupo;
      }
    });

    await expect(gateway.sia.query('SELECT 1 AS probe')).resolves.toEqual([{ valor: 1 }]);
    expect(() => {
      grupos[0].emit('error', Object.assign(new Error('caida'), { code: 'ECONNRESET' }));
    }).not.toThrow();
    await expect(gateway.sia.query('SELECT 1 AS probe')).resolves.toEqual([{ valor: 1 }]);
    expect(grupos).toHaveLength(2);
    expect(grupos[0].close).toHaveBeenCalled();
  });
});
