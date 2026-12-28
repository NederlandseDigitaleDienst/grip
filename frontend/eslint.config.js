import { defineConfigWithVueTs, vueTsConfigs } from '@vue/eslint-config-typescript';
import pluginVue from 'eslint-plugin-vue';

export default defineConfigWithVueTs(
  { ignores: ['dist/**', 'eslint.config.js'] },
  pluginVue.configs['flat/essential'],
  vueTsConfigs.strictTypeChecked,
  // The native slot attribute is how web components take content.
  { rules: { 'vue/no-deprecated-slot-attribute': 'off' } },
);
