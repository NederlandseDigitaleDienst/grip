import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import App from './App.vue';

describe('App', () => {
  it('shows one level one heading', () => {
    const titles = mount(App).findAll('nldd-title[heading-level="1"]');

    expect(titles).toHaveLength(1);
    expect(titles[0]?.attributes('text')).toBe('Budget');
  });
});
