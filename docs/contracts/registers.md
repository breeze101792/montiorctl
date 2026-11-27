# Registers — Not applicable

No register or memory map is touched directly. The only device access is MCCS
VCP codes `0x60` (input), `0xd6` (power mode) and the settings codes `0x10`,
`0x12` and `0x62` through `ddcutil`; the invocation and value contract is in
`contracts/protocols.md`.
