

import { Injectable, OnModuleDestroy } from '@nestjs/common';
import { ICheckoutRepository } from './ICheckoutRepository';
import { Redis } from 'ioredis';
import { checkoutEvent } from '../../logger';

@Injectable()
export class RedisCheckoutRepository
  implements ICheckoutRepository, OnModuleDestroy
{
  private _client: Redis;
  private _readClient: Redis;

  constructor(
    private url: string,
    private readerUrl: string,
  ) {}

  private async buildClient(url: string) {
    const client = new Redis(url);
    client.on('error', () => checkoutEvent('ERROR', 'redis_connection_error'));
    return client;
  }

  async client() {
    if (!this._client) {
      this._client = await this.buildClient(this.url);
    }
    return this._client;
  }

  async readClient() {
    if (!this._readClient) {
      this._readClient = await this.buildClient(this.readerUrl);
    }
    return this._readClient;
  }

  // Implement onModuleDestroy to clean up Redis connections
  async onModuleDestroy() {
    try {
      if (this._client) {
        await this._client.quit();
        this._client = null;
      }

      if (this._readClient) {
        await this._readClient.quit();
        this._readClient = null;
      }
    } catch (error) {
      checkoutEvent('ERROR', 'redis_close_failed');
      throw error;
    }
  }

  async get(key: string): Promise<string> {
    const client = await this.readClient();

    return client.get(key);
  }

  async set(key: string, value: string): Promise<string> {
    const client = await this.client();

    return client.set(key, value);
  }

  async remove(key: string): Promise<void> {
    const client = await this.client();
    await client.del(key);
    return Promise.resolve(null);
  }

  async health() {
    try {
      const client = await this.client();
      await client.ping();
      return true;
    } catch (error) {
      checkoutEvent('ERROR', 'redis_health_failed');
      return false;
    }
  }
}
