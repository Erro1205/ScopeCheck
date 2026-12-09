"""Issuer signatures on TAR payloads (ECDSA P-256 over the JCS form).

Every TAR contract is deployed by the Registry's one wallet, so the chain alone
cannot tell DAK's accreditation from one a forger registered through the same
Registry. Each actor therefore signs what it issues:

    proof = {type: "JcsEcdsaP256", keyId: <RFC 7638 thumbprint>, signature: <base64url r||s>}
    signed bytes = JCS(payload without "proof")

The authority's public key is the pinned trust anchor; a lab's public key is
written into its accreditation by the authority. P-256 with raw r||s is what
WebCrypto verifies, so the verify page can check signatures in the browser.
"""
from __future__ import annotations

import base64
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature

from app.core.canonical import canonical_bytes, canonicalize

PROOF_TYPE = "JcsEcdsaP256"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def jwk_thumbprint(jwk: dict) -> str:
    """RFC 7638 thumbprint of an EC public key."""
    required = {"crv": jwk["crv"], "kty": jwk["kty"], "x": jwk["x"], "y": jwk["y"]}
    return b64u(hashlib.sha256(canonicalize(required).encode()).digest())


def _public_jwk(public_key: ec.EllipticCurvePublicKey) -> dict:
    numbers = public_key.public_numbers()
    return {"kty": "EC", "crv": "P-256",
            "x": b64u(numbers.x.to_bytes(32, "big")), "y": b64u(numbers.y.to_bytes(32, "big"))}


def _public_key_from_jwk(jwk: dict) -> ec.EllipticCurvePublicKey:
    if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
        raise ValueError("only EC P-256 keys are supported")
    x = int.from_bytes(b64u_decode(jwk["x"]), "big")
    y = int.from_bytes(b64u_decode(jwk["y"]), "big")
    return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()


@dataclass
class SigningKey:
    actor_id: str
    private_key: ec.EllipticCurvePrivateKey

    @property
    def public_jwk(self) -> dict:
        return _public_jwk(self.private_key.public_key())

    @property
    def key_id(self) -> str:
        return jwk_thumbprint(self.public_jwk)


def unsigned(payload: dict) -> dict:
    return {k: v for k, v in payload.items() if k != "proof"}


def sign_payload(payload: dict, key: SigningKey) -> dict:
    body = unsigned(payload)
    der = key.private_key.sign(canonical_bytes(body), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return {**body, "proof": {"type": PROOF_TYPE, "keyId": key.key_id, "signature": b64u(signature)}}


def verify_payload(payload: dict, jwk: dict) -> bool:
    proof = payload.get("proof")
    if not isinstance(proof, dict) or proof.get("type") != PROOF_TYPE:
        return False
    try:
        if proof.get("keyId") != jwk_thumbprint(jwk):
            return False
        raw = b64u_decode(proof["signature"])
        if len(raw) != 64:
            return False
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        _public_key_from_jwk(jwk).verify(der, canonical_bytes(unsigned(payload)), ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, KeyError, ValueError, TypeError):
        return False


class KeyStore:
    """Demo key storage: one PEM per actor under DATA_DIR/keys.

    In production each authority and issuer keeps its own key (HSM, smart card);
    only public keys and signatures ever leave it.
    """

    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, actor_id: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", actor_id):
            raise ValueError(f"invalid actor id: {actor_id!r}")
        return self.directory / f"{actor_id}.pem"

    def exists(self, actor_id: str) -> bool:
        return self._path(actor_id).exists()

    def get_or_create(self, actor_id: str) -> SigningKey:
        path = self._path(actor_id)
        if path.exists():
            private_key = serialization.load_pem_private_key(path.read_bytes(), password=None)
        else:
            private_key = ec.generate_private_key(ec.SECP256R1())
            path.write_bytes(private_key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        assert isinstance(private_key, ec.EllipticCurvePrivateKey)
        return SigningKey(actor_id, private_key)
