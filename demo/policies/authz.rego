package demo.authz

import rego.v1

default allow := false

allow if {
    input.sub != ""
    input.resource == null
    input.tool in {"list_cards", "list_transactions", "list_claims"}
    "bank:read" in split(input.scope, " ")
}

allow if {
    input.sub != ""
    is_string(input.resource)
    input.resource != ""
    input.tool in {"block_card", "create_claim"}
    "bank:write" in split(input.scope, " ")
}
