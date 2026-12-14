import { parse, compileScript, compileTemplate } from 'vue/compiler-sfc';
import { readFileSync, writeFileSync } from 'fs';
import { resolve } from 'path';

const files = [
  'src/components/personalities/PersonalityCompanionOverlay.vue',
  'src/views/PersonalityStudioView.vue'
];

const out = {};

for (const rel of files) {
  try {
    const filename = resolve(rel);
    const source = readFileSync(filename, 'utf-8');
    const { descriptor, errors } = parse(source, { filename });
    if (errors && errors.length) {
      out[rel] = {
        status: 'ERROR',
        errors: errors.map((e) => (e && e.message) || String(e))
      };
      continue;
    }

    const scriptResult = compileScript(descriptor, { id: filename });
    const templateResult = compileTemplate({
      source: descriptor.template ? descriptor.template.content : '',
      filename,
      id: filename,
      bindingMetadata: scriptResult.bindings
    });

    const errs = [];
    if (templateResult.errors && templateResult.errors.length) {
      for (const e of templateResult.errors) {
        errs.push((e && e.message) || String(e));
      }
    }

    if (errs.length) {
      out[rel] = { status: 'ERROR', errors: errs };
    } else {
      out[rel] = { status: 'OK' };
    }
  } catch (err) {
    out[rel] = {
      status: 'ERROR',
      errors: [(err && err.message) || String(err)]
    };
  }
}

try {
  writeFileSync(resolve('../backend/tests/_final.txt'), JSON.stringify(out, null, 2), 'utf-8');
} catch (err) {
  console.error('Failed to write result file:', (err && err.message) || err);
}

console.log(JSON.stringify(out));