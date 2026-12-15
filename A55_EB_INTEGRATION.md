# DeathUI 9 A55 E/B integration

Target stock baselines: SM-A556E A556EXXSABYI4 and SM-A556B A556BXXSABYI1.
Goal: one shared system, with matching per-model stock vendor/ODM until a
separately validated shared vendor exists. Boot and recovery are outside scope.

## Inputs and next gate

- [BYI1 reference acquisition workflow](https://github.com/neguinmaisbrabo-design/deathui-a55-integration/actions/workflows/audit-a556b-system-reference.yml) on integration/a55-universal-vendor-boot.
- Replace the expired A556B_BYI1_URL Actions secret in that private repository
  with an authorized direct HTTPS link to the exact inventoried stock ZIP.
- Verified original ZIP SHA-256: 1d865b06d6e13fa8d9a89ef026fac16d6db7b17f1040ac9432a6dd654290f747.
- Verified super.img.lz4 SHA-256: b2f44d733f65db659348978a9f78a97419770f4da68f587a37af1a2041b88beb.
- The acquisition workflow retains the six selected stock component payloads
  and their SHA-256 reference report in a private Actions artifact for 90 days
  (subject to repo retention policy). Do not repeatedly download the full AP.

The target-selection fixture passed in run 49436792274. It checks that
missing or mismatched BYI1 references block reuse of the E-specific inputs.
It does not build a new system or establish hardware compatibility.

The original V7 packaging is reported by the collaborator to use one common
system with distinct vendor and recovery images. The release is not copied to
this fork. No binary verification of V7 packaging is claimed here.

Next: compare the actual BYI1 reference components, review any differences,
then validate the exact DeathUI 9 system against both vendor interfaces.
Keep stock safety limits, SELinux, signed services and security verification
intact. Do not merge main or publish an untested image as a stable release.
