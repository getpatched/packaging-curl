/* Distinguish a disabled Debian client feature from any other failure. */
#include <gnutls/gnutls.h>
#include <stdio.h>

int main(void)
{
    gnutls_srp_client_credentials_t creds;
    int rc;
    if (gnutls_global_init() != GNUTLS_E_SUCCESS)
        return 1;
    rc = gnutls_srp_allocate_client_credentials(&creds);
    if (rc == GNUTLS_E_SUCCESS) {
        gnutls_srp_free_client_credentials(creds);
        puts("supported");
    } else if (rc == GNUTLS_E_UNIMPLEMENTED_FEATURE) {
        puts("unimplemented");
    } else {
        fprintf(stderr, "GnuTLS SRP allocation failed (%d)\n", rc);
    }
    gnutls_global_deinit();
    return rc == GNUTLS_E_SUCCESS || rc == GNUTLS_E_UNIMPLEMENTED_FEATURE ? 0 : 1;
}
