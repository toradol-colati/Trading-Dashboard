import { describe, expect, it } from 'vitest';
import { refusal } from './api';

describe('rifiuto del server', () => {
  it("il nome del campo diventa l'etichetta del modulo", () => {
    expect(refusal('url: indirizzo non valido')).toBe('Link: indirizzo non valido');
    expect(refusal('said_at: la data della previsione è nel futuro')).toBe('Data: la data della previsione è nel futuro');
    expect(refusal('contribution_eur: Number must be less than or equal to 1000000000')).toBe('Versamento: valore non accettato');
  });
  it("un'etichetta con cui la frase comincia già non è scritta due volte", () => {
    expect(refusal('symbol: sigla non valida')).toBe('Sigla non valida');
    expect(refusal('sec_contact_email: indirizzo email non valido')).toBe('Indirizzo email non valido');
    expect(refusal('isin: ISIN non valido')).toBe('ISIN non valido');
  });
  it('un rifiuto del modulo intero resta la sua frase, con la maiuscola', () => {
    expect(refusal('valore: serve la quantità oppure il valore in euro, non entrambi')).toBe('Serve la quantità oppure il valore in euro, non entrambi');
    expect(refusal("valore: Unrecognized key(s) in object: 'other'")).toBe('Valore non accettato');
    expect(refusal('numero massimo raggiunto (60)')).toBe('Numero massimo raggiunto (60)');
    expect(refusal("WIF è già nell'elenco")).toBe("WIF è già nell'elenco");
    expect(refusal('voce non trovata')).toBe('Voce non trovata');
  });
  it('più campi rifiutati sono più frasi', () => {
    expect(refusal('author: String must contain at least 1 character(s); asset: sigla non valida')).toBe('Autore: valore non accettato. Asset: sigla non valida');
  });
  it('un campo senza etichetta resta con il suo nome', () => {
    expect(refusal('altro_campo: troppo lungo')).toBe('Altro_campo: troppo lungo');
  });
});
